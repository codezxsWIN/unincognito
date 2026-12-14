"""Public email discovery, redacted exports, and historical site observations."""
from __future__ import annotations

import json
from pathlib import Path
import re
from urllib.parse import quote, quote_plus, urlsplit

from .email_public import mailbox_quote, public_url
from .email_gravatar import parse_gravatar_profile
from .email_search import extract_page_evidence, extract_email_handles, email_queries
from .email_sources import EmailSources, hibp_account_projector, email_hashes
from .net import HIBP_TEST_CASES, HIBP_TEST_DOMAIN
from .platform_registry import identify_profile, platforms
from .public_email_sources import PublicEmailSources


class EmailPrivacy:
    def __init__(self, address):
        self.address = address
        self.sha256 = email_hashes(address)[1]
        self.token = 'email-sha256:' + self.sha256
        self.forms = [(quote(address, safe=''), quote(self.token, safe='')),
                      (quote_plus(address), quote_plus(self.token)), (address, self.token)]

    def redact(self, value):
        if isinstance(value, str):
            for original, replacement in self.forms:
                value = re.sub(re.escape(original), lambda _: replacement, value, flags=re.I)
            return value
        if isinstance(value, dict):
            result={self.redact(k): self.redact(v) for k, v in value.items()}
            if isinstance(value.get('quote'),str) and result.get('quote')!=value['quote']:
                result['quote_redacted']=True
            return result
        if isinstance(value, (list, tuple)):return [self.redact(v) for v in value]
        return value

    def restore(self, value):
        if isinstance(value, str):
            for original, replacement in self.forms:
                value = value.replace(replacement, original)
            return value
        if isinstance(value, dict):return {self.restore(k): self.restore(v) for k, v in value.items()}
        if isinstance(value, list):return [self.restore(v) for v in value]
        return value

    def export(self, result, root):
        output = self.redact(result)
        # The single explicit seed node is the only unredacted export location.
        seed = dict(url=root, kind='email_seed', type='email_seed', identifier=self.address,
                    email_sha256=self.sha256, platform='email', handle='Email seed', name='Email seed',
                    hop=0, provided_seed=True, state='operator_input', tier='seed', score=None,
                    evidence=[], facts=[], explanation='Operator-supplied email; mailbox ownership is not inferred.',
                    calculation={'identity_probability': None}, operator_decision='', namesake_status='seed_exempt')
        output['graph']['nodes'].insert(0, seed)
        return output


def legacy_gravatar_observations(response, expected_hash):
    allowed={f'https://{host}/{expected_hash}.json' for host in ('en.gravatar.com','gravatar.com','www.gravatar.com')}
    if response.url not in allowed or response.resolved_url not in ('', *allowed):
        return dict(state='unknown',rows=[],note='Gravatar response did not bind to the requested hash endpoint')
    if response.status==404:
        return dict(state='no_match',rows=[dict(site='gravatar.com',classification='no_gravatar',
                    quote='Gravatar returned HTTP 404 for the requested profile hash')],
                    note='No public profile returned for this hash')
    if response.state!='ok':return dict(state=response.state,rows=[],note=response.note)
    try:
        row = parse_gravatar_profile(json.loads(response.body), expected_hash, response.fetched_at)
    except (TypeError, ValueError) as exc:
        return dict(state='malformed', rows=[], note=str(exc))
    entry = json.loads(response.body)['entry'][0]
    profile = public_url(entry.get('profileUrl'), host='gravatar.com') or row['source_url']
    rows = [dict(row, site='Gravatar', profile_url=profile, evidence_class='public profile',
                 displayName=row['display_name'], aboutMe=row['about_me'],
                 interpretation='Public profile returned for the queried primary-email hash.')]
    for url in row['profile_urls']:
        if url == profile:
            continue
        rows.append(dict(site=urlsplit(url).hostname, profile_url=url,
                         evidence_class='published cross-link', quote=url,
                         source_url=row['source_url'], fetched_at=response.fetched_at,
                         interpretation='An outbound link published by the Gravatar profile.'))
    return dict(state='ok',rows=rows,note='Public JSON profile and outbound links; account registration is unknown')


class EmailDiscoverySources(PublicEmailSources):
    """Same provider and transport as profile scans; every query has an outcome."""
    def __init__(self,*args,expansion_ready=None,**kwargs):
        super().__init__(*args,**kwargs)
        self._source_handle_ready=False
        self.expansion_ready=expansion_ready or (lambda:False)

    def observe(self,channel,response,rows=(),state=None,note=''):
        # Commit pages arrive before pagination finishes. Reserve profile budget
        # as soon as a page contains an account, not only after the channel ends.
        if any(row.get('profile_url') and identify_profile(row['profile_url']) for row in rows):
            self._source_handle_ready=True
        return super().observe(channel,response,rows,state,note)

    def ready_to_expand(self,rows):
        return self._source_handle_ready or self.expansion_ready() or any(row.get('extracted_handles') for row in rows)

    async def gravatar(self):
        response=await self.net.async_get('https://en.gravatar.com/'+self.sha256+'.json',api=True)
        parsed=legacy_gravatar_observations(response,self.sha256)
        if parsed['state'] in ('ok','no_match'):
            return self.observe('gravatar',response,parsed['rows'],parsed['state'],parsed['note'])
        legacy=dict(source_url=response.url,state=parsed['state'],http_status=response.status)
        # Public v3 reads are supported without a key, with a smaller field set.
        response = await self.net.async_get('https://api.gravatar.com/v3/profiles/' + self.sha256, api=True)
        from .email_public import gravatar_observations
        parsed = gravatar_observations(response, self.sha256)
        result=self.observe('gravatar', response, parsed['rows'], parsed['state'], parsed['note'])
        result['legacy_endpoint']=legacy
        return result

    async def mentions(self):
        rows, coverage, proposals, seen = [], [], [], set()
        start = self.net.used
        allowance = max(1, (self.net.budget-self.net.used)//3)
        for query in email_queries(self.address):
            reason = self.net.exhaustion_reason()
            ready=self.ready_to_expand(rows)
            if reason or (ready and self.net.used-start >= allowance):
                coverage.append(dict(query=query, state='budget_exhausted' if reason else 'deferred_for_expansion',
                                     reason=reason or 'Remaining requests reserved for profile expansion', requested=False))
                continue
            search, hits = await self.providers.async_search(query)
            self.observe('public_mentions', search)
            coverage.append(dict(query=query, state='no_results' if search.state == 'ok' and not hits else search.state,
                                 source_url=search.url, source_hash=search.body_hash, fetched_at=search.fetched_at,
                                 http_status=search.status,requested=bool(search.status),result_count=len(hits),
                                 cache_hit=bool(getattr(search,'_event',{}).get('cached'))))
            for hit in hits:
                url = public_url(hit.get('url')) if isinstance(hit, dict) else None
                if not url or url in seen:continue
                seen.add(url)
                ready=self.ready_to_expand(rows)
                if self.net.exhaustion_reason() or (ready and self.net.used-start >= allowance):
                    proposals.append(dict(url=url, state='budget_exhausted', reason='Public-page fetch deferred by shared budget'))
                    continue
                response = await self.net.async_get(url)
                original=response
                capture=None
                if original.status in (403,429):
                    from .archive_fallback import cdx_url,select_capture
                    index=await self.net.async_get(cdx_url(url),api=True,_no_redirects=True)
                    if index.state=='ok':
                        try:capture=select_capture(index.json(),url)
                        except ValueError:capture=None
                    if capture:
                        snapshot=f'https://web.archive.org/web/{capture}id_/{url}'
                        archived=await self.net.async_get(snapshot,_no_redirects=True)
                        if archived.state=='ok' and archived.resolved_url in ('',snapshot):
                            response=archived
                    proposals.append(dict(url=url,state=original.state,http_status=original.status,
                                          archive_lookup_state=index.state,archive_capture=capture,
                                          archive_used=response is not original))
                quotation = mailbox_quote(response.body, response.headers.get('content-type', ''), self.address) if response.state == 'ok' else ''
                if not quotation:
                    proposals.append(dict(url=url, state=response.state if response.state != 'ok' else 'no_literal_email',
                                          source_hash=response.body_hash, fetched_at=response.fetched_at))
                    continue
                extracted,links,line = extract_page_evidence(response.body,url if capture else response.resolved_url or url,self.address)
                row = dict(site=url, profile_url=url, evidence_class='public mention', type='email_in_public_page',
                           quote=line or quotation, page_url=url, page_hash=response.body_hash,
                           platform_links=links,historical=response is not original,capture_timestamp=capture,
                           extracted_handles=[item['handle'] for item in extracted], extracted_profiles=extracted,
                           interpretation='Email and handles co-occur on a fetched public page; identity is not confirmed.')
                rows.extend(self.observe('public_mentions', response, [row])['rows'])
        incomplete=any(item['state'] not in ('ok','no_results') for item in coverage)
        state='partial' if rows and incomplete else 'ok' if rows else 'unknown' if incomplete else 'no_match'
        return dict(channel='public_mentions', state=state, rows=rows,
                    query_coverage=coverage, proposals=proposals,
                    note='Exact email must be present on a fetched page; local-part searches alone do not bind a result.')


def _breach_observation(response, test_data=False):
    result=EmailSources.hibp_account_result(response)
    for row in result['rows']:
        row.update(source_hash=response.body_hash,fetched_at=response.fetched_at,
                   observation_source_url=response.url,http_status=response.status)
        if test_data:row['test_data']=True
    if test_data:
        result['test_data']=True
        result['note']='Vendor-owned synthetic HIBP test data; no mailbox-control claim.'
    return result


async def registration_observations(engine, address, key=None):
    """HIBP needs a verified mailbox except for the vendor's public test cases."""
    test_case = address.casefold().removesuffix('@' + HIBP_TEST_DOMAIN)
    if address.casefold() == test_case+'@'+HIBP_TEST_DOMAIN and test_case in HIBP_TEST_CASES:
        response = await engine.net.async_hibp_test_account(test_case, hibp_account_projector)
        return _breach_observation(response,True)
    from .email_verification import EmailVerifier
    verifier = EmailVerifier(engine.store)
    try:verifier.authorize(engine.subject_id, address)
    except PermissionError:
        return dict(channel='hibp', state='verification_required', rows=[],
                    note='No breach lookup dispatched: this mailbox has no delivered-code ownership grant.')
    response = await engine.net.async_hibp_account(address, hibp_account_projector, key,
        mailbox_authorize=lambda: verifier.authorize(engine.subject_id, address))
    return _breach_observation(response)


def registration_table(channels):
    """A site observation table, with current registration explicitly unknown."""
    sites = {}
    registry=platforms()
    def site_key(value):
        host=(urlsplit(value).hostname if '://' in value else value).casefold().removeprefix('www.')
        matched=next((p for p in registry if p.accepts_host(host) or
                      any(host.endswith('.'+item.removeprefix('*.')) for item in p.hosts)),None)
        return (matched.hosts[0].removeprefix('*.').removeprefix('www.') if matched else host),matched
    for platform in registry:
        host = platform.hosts[0].removeprefix('*.').removeprefix('www.')
        sites.setdefault(host, dict(site=host, platform=platform.name, registration_status='unknown',
                                   confidence_tier='minimal', evidence=[], channels={}))
    states = {channel['channel']: channel['state'] for channel in channels}
    for channel in channels:
        name=channel['channel']
        if name not in ('hibp', 'gravatar', 'public_commits', 'public_mentions'):continue
        for row in channel.get('rows', []):
            if name in ('public_commits','public_mentions'):
                if not all(row.get(key) for key in ('quote','source_url','source_hash','fetched_at')):continue
                # Attribute public email evidence to the page/account actually
                # observed, never to every social link that page mentions.
                site=row.get('profile_url') or row['source_url']
            else:
                site=row.get('site')
            if not site:continue
            if name == 'gravatar':
                if row.get('evidence_class') != 'public profile':continue
                site = 'gravatar.com'
            site,matched=site_key(site)
            if not site:continue
            slot = sites.setdefault(site, dict(site=site, platform=matched.name if matched else None,
                                               registration_status='unknown', confidence_tier='minimal', evidence=[], channels={}))
            source_host=urlsplit(row.get('source_url','')).hostname
            family=site_key(source_host)[0] if source_host else name
            observation=dict(row,channel=name,source_family=family)
            if not any((e.get('source_hash'),e.get('quote'),e.get('source_url'),e.get('profile_url'))==
                       (row.get('source_hash'),row.get('quote'),row.get('source_url'),row.get('profile_url'))
                       for e in slot['evidence']):
                slot['evidence'].append(observation)
            slot['channels'][name] = row.get('classification', row.get('evidence_class', 'unknown'))
            families={e['source_family'] for e in slot['evidence']}
            slot['confidence_tier'] = 'high' if len(families) > 1 else 'medium'
    for slot in sites.values():
        for channel in ('hibp', 'gravatar'):
            slot['channels'].setdefault(channel, states.get(channel, 'not_requested'))
        slot['channels']['reset'] = 'not_implemented'
    return sorted(sites.values(),key=lambda row:(not bool(row['evidence']),row['site']))


def write_email_artifacts(result, directory):
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    if result.get('public_web_mode'):
        discovery = target/'email_discovery_evidence.json'
        identities = target/'discovered_identities.json'
        discovery.write_text(json.dumps({'evidence': result.get('email_discovery_evidence', [])},
                                       indent=2, ensure_ascii=False), encoding='utf-8')
        identities.write_text(json.dumps({'identities': result.get('discovered_identities', [])},
                                        indent=2, ensure_ascii=False), encoding='utf-8')
        return [str(discovery), str(identities)]
    table = target/'email_registration_table.json'
    discovery = target/'email_discovery_evidence.json'
    table.write_text(json.dumps({'sites': result.get('email_registration_table', [])}, indent=2, ensure_ascii=False), encoding='utf-8')
    discovery.write_text(json.dumps({'evidence': result.get('email_discovery_evidence', []),
                                    'email_wave2_queue': result.get('email_wave2_queue', [])}, indent=2, ensure_ascii=False), encoding='utf-8')
    return [str(table), str(discovery)]
