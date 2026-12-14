"""Public email observations using the investigation's existing authorized transport.

No mailbox grant, inbox access, breach lookup, or account-status oracle is used.
"""
import asyncio
import os
from urllib.parse import urlencode
from .email_sources import email_hashes
from .email_public import gravatar_observations,keyserver_observations,commit_observations,mailbox_quote,public_url


class PublicEmailSources:
    def __init__(self,address,net,providers,*,include_mentions=True):
        self.address,self.net,self.providers=address,net,providers
        self.include_mentions=include_mentions
        self.sha256=email_hashes(address)[1]
        self.responses={}

    def observe(self,channel,response,rows=(),state=None,note=''):
        self.responses[(response.url,response.body_hash)]=response
        result=[]
        for row in rows:
            result.append(dict(row,channel=channel,source_url=response.url,source_hash=response.body_hash,
                fetched_at=response.fetched_at,quote_format=row.get('quote_format','parsed provider fields')))
        return dict(channel=channel,state=state or response.state,note=note or response.note,
                    source_url=response.url,http_status=response.status,source_hash=response.body_hash,
                    fetched_at=response.fetched_at,rows=result)

    async def gravatar(self):
        endpoint='https://api.gravatar.com/v3/profiles/'+self.sha256
        if not self.net.credential('GRAVATAR_API_KEY') and (self.net.mode=='live' or self.net.cached(endpoint) is None):
            return dict(channel='gravatar',state='not_configured',note='GRAVATAR_API_KEY is not configured',rows=[])
        response=await self.net.async_get(endpoint,api=True)
        parsed=gravatar_observations(response,self.sha256)
        return self.observe('gravatar',response,parsed['rows'],parsed['state'],parsed['note'])

    async def keyserver(self):
        endpoint='https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':self.address})
        self.net.minimum_intervals['keys.openpgp.org']=60
        response=await self.net.async_get(endpoint,api=True)
        parsed=keyserver_observations(response,self.address)
        return self.observe('pgp_keyserver',response,parsed['rows'],parsed['state'],parsed['note'])

    async def commits(self):
        rows=[];pages=[];failures=[];seen=set();partial=False
        for role in ('author','committer'):
            for page in range(1,11):
                if self.net.exhaustion_reason():
                    failures.append(self.net.exhaustion_reason());break
                endpoint='https://api.github.com/search/commits?'+urlencode({'q':role+'-email:"'+self.address+'"','per_page':100,'page':page})
                response=await self.net.async_get(endpoint,api=True)
                if response.state!='ok':
                    failures.append(response.state);pages.append(self.observe('public_commits',response));break
                data=response.json()
                try:parsed=commit_observations(data,self.address,role=role)
                except ValueError as exc:
                    failures.append('malformed');pages.append(self.observe('public_commits',response,state='malformed',note=str(exc)));break
                unique=[]
                for row in parsed['rows']:
                    key=(row['commit_url'],role)
                    if key not in seen:unique.append(row);seen.add(key)
                observation=self.observe('public_commits',response,unique,parsed['state'])
                rows.extend(observation['rows']);pages.append(dict(observation,rows=[]))
                partial=partial or bool(data.get('incomplete_results')) or data['total_count']>1000
                if page*100>=min(data['total_count'],1000):break
        return dict(channel='public_commits',state='partial' if rows and (partial or failures) else 'ok' if rows else 'unknown' if failures or partial else 'no_match',
            rows=rows,pages=pages,note='Public author and committer metadata; unsigned fields do not prove identity. Search is capped at 1000 results per role.',
            unresolved_states=failures,incomplete=partial or bool(failures))

    async def mentions(self):
        query='"'+self.address+'"'
        search,hits=await self.providers.async_search(query)
        observed=self.observe('public_mentions',search)
        rows=[];failures=[];seen=set();proposals=[]
        if search.state!='ok':return observed
        for hit in hits:
            url=public_url(hit.get('url')) if isinstance(hit,dict) else ''
            if not url or url in seen:continue
            seen.add(url);proposals.append(dict(url=url,title=hit.get('title',''),description=hit.get('description','')))
            if self.net.exhaustion_reason():failures.append(self.net.exhaustion_reason());continue
            response=await self.net.async_get(url)
            quote=mailbox_quote(response.body,response.headers.get('content-type',''),self.address) if response.state=='ok' else ''
            if quote:
                row=dict(site=url,profile_url=url,evidence_class='public mention',quote=quote,
                    quote_format='Public HTML/plain text or mailto field',interpretation='Exact email published on this page; page attribution and account ownership remain unverified.')
                rows.extend(self.observe('public_mentions',response,[row])['rows'])
            else:failures.append(response.state if response.state!='ok' else 'no_literal_mention')
        return dict(observed,rows=rows,proposals=proposals,query=query,unresolved_states=failures,
            state='partial' if rows and failures else 'ok' if rows else 'unknown' if failures else 'no_match')

    async def run(self):
        async def guarded(name,method):
            token=self.net.request_context.set({'email_channel':name})
            try:return await method()
            except Exception as exc:
                return dict(channel=name,state='error',note=type(exc).__name__+': '+str(exc),rows=[])
            finally:self.net.request_context.reset(token)
        methods=[('gravatar',self.gravatar),('pgp_keyserver',self.keyserver),('public_commits',self.commits)]
        if self.include_mentions:methods.append(('public_mentions',self.mentions))
        tasks=[asyncio.create_task(guarded(name,method)) for name,method in methods]
        try:
            for task in asyncio.as_completed(tasks):yield await task
        finally:
            for task in tasks:
                if not task.done():task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
