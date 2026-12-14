"""Verified-mailbox sources. Historical exposure is never current registration."""
from __future__ import annotations
import asyncio
import hashlib
import json
import re
from urllib.parse import urlsplit,urlencode
from .email_verification import EmailVerifier
from .net import Transport
from .email_public import keyserver_observations,same_mailbox,mailbox_quote,normalize_domain,rdap_projection,RdapEmailTransport,public_url,commit_observations,gravatar_observations
from .providers import Providers
from .model import now,source_family
from .email_oracle import validate_oracle_options,mozilla_status
from .platform_registry import platforms
from .email_hibp import hibp_account_projector, breach_evidence


def email_hashes(address):
    normalized=address.strip().lower().encode('utf-8')
    return hashlib.sha1(normalized).hexdigest().upper(),hashlib.sha256(normalized).hexdigest()


def hibp_projector(expected_suffix):
    if not re.fullmatch(r'[A-F0-9]{34}',expected_suffix):raise ValueError('Invalid email hash suffix')
    def project(body):
        records=json.loads(body)
        if not isinstance(records,list):raise ValueError('Expected an email range array')
        matching=None
        for record in records:
            # Inspect only the hash selector on unrelated records. Their breach
            # lists are neither used nor copied to a receipt.
            if not isinstance(record,dict) or not isinstance(record.get('hashSuffix'),str):
                raise ValueError('Malformed email range selector')
            suffix=record['hashSuffix'].upper()
            if not re.fullmatch(r'[A-F0-9]{34}',suffix):raise ValueError('Malformed email range selector')
            if suffix!=expected_suffix:continue
            if matching is not None:raise ValueError('Duplicate matching email range row')
            websites=record.get('websites')
            if not isinstance(websites,list) or any(not isinstance(site,str) or not site.strip() or len(site)>200 for site in websites):
                raise ValueError('Malformed matching breach list')
            matching=sorted(set(websites))
        return json.dumps(dict(queried_suffix=expected_suffix,matched=matching is not None,
            websites=matching or [],coverage='Public HIBP email range; sensitive and retired breaches excluded'),sort_keys=True)
    return project





def merge_email_site_evidence(channels):
    """Merge observations, never convert historical/public evidence to registration."""
    sites = {}
    for channel in channels:
        for row in channel['rows']:
            if not row.get('site'):continue
            site = row['site']
            if channel['channel'] == 'gravatar':
                site = (urlsplit(row.get('profile_url', '')).hostname or site).removeprefix('www.')
            key = site.casefold()
            platform = row.get('platform') or next((item.name for item in platforms() if item.accepts_host(site)), None)
            group = sites.setdefault(key, dict(site=site, platform=platform, registration_status='unknown',
                                              confidence_tier='medium', sources=[], evidence_types=[], evidence=[]))
            identity = (channel['channel'], row.get('source_url'), row.get('quote'))
            if any((item['channel'], item.get('source_url'), item.get('quote')) == identity for item in group['evidence']):continue
            group['evidence'].append(dict(row, channel=channel['channel']))
            if channel['channel'] not in group['sources']:group['sources'].append(channel['channel'])
            evidence_type = row.get('evidence_class', row.get('classification', 'unknown'))
            if evidence_type not in group['evidence_types']:group['evidence_types'].append(evidence_type)
            group['confidence_tier'] = 'high' if len(group['sources']) > 1 else 'medium'
    for group in sites.values():
        group['sources'].sort()
        group['evidence_types'].sort()
    return [sites[key] for key in sorted(sites)]


class EmailSources:
    """Every request, cache read and retry rechecks the delivered-code grant."""
    def __init__(self,store,subject_id,address,cache,mode='live',budget=20,domains=(),confirm_own_domains=False,
                 oracle_enabled=False,oracle_sites=(),acknowledge_oracle_warning=False,hibp_mode='range',hibp_key=None):
        self.verifier=EmailVerifier(store)
        self.grant=self.verifier.authorize(subject_id,address)  # before cache/transport creation
        self.subject_id,self.address=subject_id,self.grant['email']
        if hibp_mode not in ('range', 'account'):raise ValueError('HIBP mode must be range or account')
        self.hibp_mode,self._hibp_key=hibp_mode,hibp_key
        self.oracle_sites=validate_oracle_options(oracle_enabled,oracle_sites,acknowledge_oracle_warning)
        if domains and confirm_own_domains is not True:raise PermissionError('Confirm ownership of each supplied domain before RDAP lookup')
        if isinstance(domains,str) or not isinstance(domains,(list,tuple)) or len(domains)>5:raise ValueError('Supply at most five owned domains')
        self.domains=list(dict.fromkeys(normalize_domain(value) for value in domains))
        self.sha1,self.sha256=email_hashes(self.address)
        self.net=Transport(cache,mode,budget,authorize=lambda:self.verifier.authorize(subject_id,self.address))
        self.providers=Providers(self.net)

    @staticmethod
    def outcome(channel,response,rows=None,state=None,note=''):
        return dict(channel=channel,state=state or response.state,note=note or response.note,
            source_url=response.resolved_url or response.url.split('#',1)[0],timestamp=response.fetched_at,
            body_hash=response.body_hash,projection_type=response.projection_type,rows=rows or [])

    async def hibp(self):
        if self.hibp_mode == 'account':return await self.hibp_account()
        response=await self.net.async_get_projection('https://haveibeenpwned.com/api/v3/breachedaccount/range/'+self.sha1[:6],
            hibp_projector(self.sha1[6:]),self.sha256)
        if response.state!='ok':
            # The range endpoint is documented to return 200 for every prefix;
            # a 404 is an endpoint failure, never evidence about this mailbox.
            return self.outcome('hibp',response,state='unknown' if response.state=='absent' else None)
        data=response.json()
        if (response.projection_type!='hibp-email-match' or not isinstance(data,dict)
            or data.get('queried_suffix')!=self.sha1[6:] or type(data.get('matched')) is not bool
            or not isinstance(data.get('websites'),list)
            or any(not isinstance(site,str) or not site for site in data['websites'])
            or (not data['matched'] and data['websites'])):
            return self.outcome('hibp',response,state='malformed',note='Saved projection does not bind to this verified mailbox')
        rows=[dict(site=site,evidence_class='breach',quote=json.dumps(dict(breach_name=site,matched_email_hash=True)),
            interpretation='Historical appearance in a named dataset; current registration is unknown. Dataset verification and spam-list classification have not been checked.',
            confidence='Hash match in HIBP; not a calibrated probability of account ownership') for site in data['websites']]
        return self.outcome('hibp',response,rows,state='ok' if rows else 'no_match',
            note='Only the matching row is retained. Coverage excludes sensitive and retired breaches; no current-registration claim.')

    async def hibp_account(self):
        response = await self.net.async_hibp_account(self.address, hibp_account_projector, self._hibp_key)
        return self.hibp_account_result(response)

    @staticmethod
    def hibp_account_result(response):
        """Parse the same projected response for verified-mailbox and vendor tests."""
        url = response.resolved_url or response.url.split('#', 1)[0]
        if response.status == 404:
            rows = [dict(site=None, classification='not_in_breaches', evidence='HIBP returned 404',
                         quote='HIBP returned 404', source='hibp', source_url=url,
                         interpretation='No publicly disclosable matching breaches; current registration is unknown.')]
            return EmailSources.outcome('hibp', response, rows, state='no_match')
        if response.status == 401 or (response.status == 0 and response.note.startswith('HIBP API key missing')):
            rows = [dict(site=None, classification='hibp_key_missing', evidence='HIBP key missing or rejected',
                         quote='HIBP key missing or rejected', source='hibp', source_url=url)]
            return EmailSources.outcome('hibp', response, rows, state='unknown')
        if response.state != 'ok':return EmailSources.outcome('hibp', response)
        data = response.json()
        if response.projection_type != 'hibp-account-breaches' or not isinstance(data, dict) or not isinstance(data.get('breaches'), list):
            return EmailSources.outcome('hibp', response, state='malformed', note='Invalid saved breach metadata')
        try:
            breaches = json.loads(hibp_account_projector(json.dumps(data['breaches'])))['breaches']
        except (TypeError, ValueError):
            return EmailSources.outcome('hibp', response, state='malformed', note='Invalid saved breach metadata')
        rows = [dict(row, site=row['site'] or breach['Name'], source='hibp',
                     evidence_class='breach', classification='historical_breach_exposure',
                     confidence_tier='medium',
                     interpretation='Historical exposure in a breach dataset; current site registration is unknown.')
                for row, breach in zip(breach_evidence(breaches, response.fetched_at), breaches)]
        return EmailSources.outcome('hibp', response, rows, state='ok' if rows else 'no_match',
                            note='Breach metadata for the verified mailbox; no current-registration claim.')

    async def gravatar(self):
        response=await self.net.async_get('https://api.gravatar.com/v3/profiles/'+self.sha256,api=True)
        parsed=gravatar_observations(response,self.sha256)
        return self.outcome('gravatar',response,parsed['rows'],state=parsed['state'],note=parsed['note'])

    async def keyserver(self):
        endpoint='https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':self.address})
        self.net.minimum_intervals['keys.openpgp.org']=60
        offset=len(self.net.http_attempts);token=self.net.request_context.set({'email_channel':'pgp_keyserver'})
        try:response=await self.net.async_get(endpoint,api=True)
        finally:self.net.request_context.reset(token)
        if any(event.get('email_channel')=='pgp_keyserver' for event in self.net.http_attempts[offset:]):
            self.net.remember_cooldown('keys.openpgp.org',60)
        parsed=keyserver_observations(response,self.address)
        return self.outcome('pgp_keyserver',response,parsed['rows'],state=parsed['state'],note=parsed['note'])

    async def commits(self):
        query='author-email:"'+self.address+'"'
        response=await self.net.async_get('https://api.github.com/search/commits?'+urlencode({'q':query,'per_page':20}),api=True)
        if response.state!='ok':return self.outcome('public_commits',response)
        try:parsed=commit_observations(response.json(),self.address)
        except ValueError as exc:return self.outcome('public_commits',response,state='malformed',note=str(exc))
        return self.outcome('public_commits',response,parsed['rows'],state=parsed['state'],note='Bounded to 20 search records; incomplete/paginated results do not establish absence.')

    async def public_mentions(self,mailing=False):
        channel='mailing_archives' if mailing else 'public_mentions'
        quoted='"'+self.address+'"'
        queries=[quoted+' site:lore.kernel.org',quoted+' site:groups.google.com',quoted+' "mailing list"'] if mailing else [quoted]
        rows=[];sources=[];seen=set();failures=[]
        for query in queries:
            response,hits=await self.providers.async_search(query);sources.append(response)
            if response.state!='ok':failures.append(response.state);continue
            for hit in hits[:3]:
                url=public_url(hit.get('url')) if isinstance(hit,dict) else ''
                if not url or url in seen:continue
                host=urlsplit(url).hostname or ''
                if mailing and not (host in ('lore.kernel.org','groups.google.com') or host.startswith('lists.')):continue
                seen.add(url);page=await self.net.async_get(url)
                quotation=mailbox_quote(page.body,page.headers.get('content-type',''),self.address) if page.state=='ok' else ''
                if quotation:
                    rows.append(dict(site=host,evidence_class='public mention',profile_url=url,source_url=page.resolved_url or url,
                        quote=quotation,quote_format='Public HTML/plain text or mailto field',timestamp=page.fetched_at,body_hash=page.body_hash,
                        interpretation='Exact mailbox string on a fetched public '+('archive page; sender attribution is not established.' if mailing else 'page; registration and account ownership are not established.'),
                        confidence='Direct public-page observation; not an identity probability'))
                else:
                    failures.append(page.state if page.state!='ok' else 'no_literal_mention')
        last=sources[-1]
        state='partial' if rows and failures else 'ok' if rows else 'unknown' if failures else 'no_match'
        result=self.outcome(channel,last,rows,state=state,note='Bounded indexed search plus direct page verification; inaccessible pages and missing snippets are not account absence.')
        result['queries']=queries;result['unresolved_states']=failures
        return result

    async def whois(self):
        if not self.domains:
            return dict(channel='whois',state='not_requested',note='Supply and confirm an owned domain; the mailbox provider domain is never assumed to be yours.',rows=[],source_url='',timestamp=now(),body_hash='',projection_type='')
        rows=[];outcomes=[]
        for domain in self.domains:
            # RDAP contact records are projected before persistence. The child
            # cache is partitioned by the exact verified address, and its budget
            # and wall-clock accounting remain part of the parent investigation.
            net=RdapEmailTransport(self.net.cache/'rdap-email'/hashlib.sha256(self.address.encode()).hexdigest(),self.net.mode,
                max(0,self.net.budget-self.net.used),authorize=self.net.authorize,address=self.address,domain=domain)
            net.started=self.net.started
            async with net:response=await net.async_get('https://rdap.org/domain/'+domain,api=True)
            self.net.used+=net.used;self.net.events.extend(net.events)
            self.net.http_attempts.extend(dict(event,email_channel='whois') for event in net.http_attempts)
            if response.state!='ok':outcomes.append(dict(domain=domain,state='unknown' if response.state=='absent' else response.state));continue
            try:data=rdap_projection(response.json(),self.address,domain)
            except (ValueError,TypeError):outcomes.append(dict(domain=domain,state='malformed'));continue
            outcomes.append(dict(domain=domain,state='partial' if data['truncated'] else 'ok'))
            if data['matches']:
                rows.append(dict(site=domain,evidence_class='public mention',source_url=response.resolved_url or response.url,
                    timestamp=response.fetched_at,body_hash=response.body_hash,quote=json.dumps(data['matches'],ensure_ascii=False),
                    interpretation='Verified mailbox appears in the supplied domain public RDAP record; registrar/technical roles do not prove registrant ownership.',
                    confidence='Exact mailbox match in public registration metadata; other contact data discarded'))
        state='partial' if any(value['state']!='ok' for value in outcomes) else 'ok' if rows else 'no_match'
        result=self.outcome('whois',response,rows,state=state,note='Only matching email contact fields retained; missing/redacted records do not establish account absence.')
        result['domains']=outcomes
        return result

    def snapshot(self,channels):
        for channel in channels:
            for row in channel['rows']:
                for key in ('source_url','timestamp','body_hash'):row.setdefault(key,channel[key])
                row['source_family']=source_family(row['source_url']);row['channel']=channel['channel']
        distinct={}
        for channel in channels:
            for row in channel['rows']:
                key=(row['source_family'],row['source_url'],row.get('profile_url',''),row['quote'])
                if key in distinct:
                    if row['channel'] not in distinct[key]['channels']:distinct[key]['channels'].append(row['channel'])
                else:distinct[key]=dict(row,channels=[row['channel']])
        return dict(subject_id=self.subject_id,email=self.address,mode=self.net.mode,channels=channels,
            rows=list(distinct.values()),owned_domains=self.domains,domain_ownership_confirmed=bool(self.domains),
            requests=self.net.used,events=self.net.events,http_attempts=self.net.http_attempts,
            oracle_enabled=bool(self.oracle_sites),oracle_sites=self.oracle_sites,
            scope='Seven public-source channels plus an optional one-site oracle (1/20 target sites). Historical exposure and public mentions do not prove current registration.')

    async def oracle(self):
        if not self.oracle_sites:
            return dict(channel='oracle',state='not_requested',rows=[],source_url='',timestamp=now(),body_hash='',projection_type='',
                note='Disabled by default. Delivered-code verification, global enablement, per-site opt-in and warning acknowledgement are required. Mozilla only: 1/20 target sites.')
        return await mozilla_status(self)

    async def run(self,progress=None):
        channels=[]
        async with self.net:
            tasks=[asyncio.create_task(channel) for channel in (self.hibp(),self.gravatar(),self.keyserver(),self.commits(),self.public_mentions(),self.public_mentions(mailing=True))]
            try:
                for task in asyncio.as_completed(tasks):
                    channels.append(await task)
                    self.verifier.authorize(self.subject_id,self.address)
                    if progress:progress(self.snapshot(channels))
                channels.append(await self.whois())
                if progress:progress(self.snapshot(channels))
                channels.append(await self.oracle())
            finally:
                for task in tasks:
                    if not task.done():task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
        self.verifier.authorize(self.subject_id,self.address)
        return self.snapshot(channels)

    async def run_site_evidence(self):
        """Run the breach and public-profile paths concurrently, without reset calls."""
        async with self.net:
            tasks = [asyncio.create_task(self.hibp()), asyncio.create_task(self.gravatar())]
            try:
                channels = await asyncio.gather(*tasks)
            finally:
                for task in tasks:
                    if not task.done():task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        self.verifier.authorize(self.subject_id, self.address)
        result = self.snapshot(channels)
        result['site_table'] = merge_email_site_evidence(channels)
        result['scope'] = ('Historical HIBP breach evidence and public Gravatar observations; current registration is unknown. '
                           'Confidence describes evidence association, not current registration or deliverability.')
        return result
