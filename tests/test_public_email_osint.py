"""Focused protocol/scheduling cases; live receipts are a separate acceptance check."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,AsyncMock
from urllib.parse import urlencode
from unincognito.net import Transport,Response
from unincognito.providers import Providers,Page,search_url
from unincognito.public_email_sources import PublicEmailSources
from unincognito.scan_limits import scan_limits
from unincognito.engine import Engine
from unincognito.store import Store
from unincognito.email_public import commit_observations

ADDRESS='synthetic.alias@example.org'
STAMP='2026-01-01T00:00:00Z'


class PublicEmailTests(unittest.TestCase):
    def receipt(self,net,url,data,status=200,state='ok',mime='application/json'):
        response=Response(url,status,json.dumps(data) if not isinstance(data,str) else data,{'content-type':mime},STAMP,state)
        net.put(response);return response

    def test_profiles_are_explicit_and_bounded(self):
        self.assertEqual(scan_limits(identifier=True),dict(profile='deep',requests=1000,seconds=1200,waves=3))
        self.assertEqual(scan_limits('quick')['requests'],200)
        for args in ({'profile':'invalid'},{'budget':True},{'budget':10001}):
            with self.assertRaises(ValueError):scan_limits(**args)

    def test_gravatar_hash_and_published_links_are_sourced_without_mailbox_grant(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');channel=PublicEmailSources(ADDRESS,net,Providers(net))
            endpoint='https://api.gravatar.com/v3/profiles/'+channel.sha256
            receipt=self.receipt(net,endpoint,dict(hash=channel.sha256,profile_url='https://gravatar.com/synthetic',display_name='Synthetic',verified_accounts=[dict(url='https://github.com/synthetic',is_hidden=False)]))
            result=asyncio.run(channel.gravatar())
            self.assertEqual(result['state'],'ok');self.assertEqual(len(result['rows']),2)
            self.assertTrue(all(r['source_hash']==receipt.body_hash for r in result['rows']))
            self.assertFalse(net.http_attempts)

    def test_gravatar_access_errors_are_not_absence(self):
        for status,state in ((403,'blocked'),(429,'rate_limited')):
            with tempfile.TemporaryDirectory() as folder:
                net=Transport(folder,'offline');c=PublicEmailSources(ADDRESS,net,Providers(net))
                self.receipt(net,'https://api.gravatar.com/v3/profiles/'+c.sha256,{},status,state)
                self.assertEqual(asyncio.run(c.gravatar())['state'],state)

    def test_commit_pagination_keeps_more_than_twenty_and_correct_email_role(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');c=PublicEmailSources(ADDRESS,net,Providers(net))
            for page,count in ((1,100),(2,21)):
                items=[]
                for index in range((page-1)*100,(page-1)*100+count):
                    items.append(dict(html_url='https://github.com/example/repo/commit/'+f'{index:040x}',commit={'author':dict(email=ADDRESS,name='Synthetic')},author=dict(login='synthetic',html_url='https://github.com/synthetic')))
                endpoint='https://api.github.com/search/commits?'+urlencode({'q':'author-email:"'+ADDRESS+'"','per_page':100,'page':page})
                self.receipt(net,endpoint,dict(items=items,total_count=121,incomplete_results=False))
            endpoint='https://api.github.com/search/commits?'+urlencode({'q':'committer-email:"'+ADDRESS+'"','per_page':100,'page':1})
            self.receipt(net,endpoint,dict(items=[],total_count=0,incomplete_results=False))
            result=asyncio.run(c.commits())
            self.assertEqual(len(result['rows']),121);self.assertEqual(len(result['pages']),3)
            self.assertEqual(result['state'],'ok');self.assertTrue(all(r['role']=='author' for r in result['rows']))
            self.assertFalse(net.http_attempts)

    def test_public_mention_requires_literal_email_on_fetched_page(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');p=Providers(net,search_provider='brave');c=PublicEmailSources(ADDRESS,net,p)
            self.receipt(net,search_url('"'+ADDRESS+'"'),{'web':{'results':[dict(url='https://example.org/about',title='About')]}})
            self.receipt(net,'https://example.org/about','<p>Reach me: '+ADDRESS+'</p>',mime='text/html')
            result=asyncio.run(c.mentions())
            self.assertEqual(result['state'],'ok');self.assertIn(ADDRESS,result['rows'][0]['quote'])
            self.assertEqual(result['rows'][0]['source_url'],'https://example.org/about')

    def test_committer_match_does_not_attribute_repository_owner_or_author(self):
        item=dict(html_url='https://github.com/owner/repo/commit/'+'a'*40,
            commit={'author':{'email':'different@example.org'},'committer':{'email':ADDRESS}},
            author={'login':'wrongauthor','html_url':'https://github.com/wrongauthor'},
            committer={'login':'rightcommitter','html_url':'https://github.com/rightcommitter'})
        parsed=commit_observations(dict(items=[item],total_count=1,incomplete_results=False),ADDRESS,role='committer')
        self.assertEqual(parsed['rows'][0]['profile_url'],'https://github.com/rightcommitter')
        self.assertFalse(commit_observations(dict(items=[item],total_count=1,incomplete_results=False),ADDRESS)['rows'])

    def test_concurrent_requests_and_retries_cannot_exceed_budget(self):
        async def exercise(folder):
            async with Transport(folder,'live',budget=3,max_attempts=1) as net:
                with patch('unincognito.net.check_public'),patch.object(net,'_request',AsyncMock(return_value=(200,{'content-type':'application/json'},b'{}'))):
                    results=await asyncio.gather(*(net.async_get(f'https://host{i}.example.org/api',api=True) for i in range(12)))
                self.assertEqual(net.used,3);self.assertEqual(len(net.http_attempts),3)
                self.assertEqual(sum(r.status==200 for r in results),3)
        with tempfile.TemporaryDirectory() as folder:asyncio.run(exercise(folder))

    def test_deadline_is_distinct_from_request_exhaustion(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live',budget=10,time_limit=1);net.started-=2
            result=asyncio.run(net.async_get('https://example.org/api',api=True))
            self.assertIn('deadline',result.note);self.assertEqual(net.used,0)

    def test_missing_gravatar_key_does_not_disable_other_channels(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{},clear=True):
            net=Transport(folder,'live');c=PublicEmailSources(ADDRESS,net,Providers(net))
            self.assertEqual(asyncio.run(c.gravatar())['state'],'not_configured');self.assertEqual(net.used,0)

    def test_unfinished_wave_queue_and_coverage_persist_for_each_stop_reason(self):
        for deadline in (False,True):
            with tempfile.TemporaryDirectory() as folder:
                store=Store(Path(folder)/'db');store.confirm('s',ADDRESS,{'seed_email':ADDRESS},True,True)
                engine=Engine(store,'s',Path(folder)/'cache','offline',budget=2)
                response=Response('https://dev.to/synthetic',200,'Synthetic',{},STAMP,'ok')
                engine.add(response.url,engine.root,'seed',response,'Synthetic indexed lead',0)
                if deadline:engine.net.started-=engine.time_limit+1
                else:engine.net.used=2
                asyncio.run(engine.async_public_identifier_expansion())
                self.assertTrue(engine.expansion_queue)
                self.assertEqual(engine.expansion_queue[0]['state'],'unattempted')
                label='deadline_exhausted' if deadline else 'budget_exhausted'
                self.assertEqual({r['result'] for r in engine.coverage_matrix()},{label})
                self.assertEqual(engine.request_limit,2)

    def test_three_wave_public_links_expand_from_fetched_email_evidence_without_mailbox_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'db');store.confirm('s',ADDRESS,{'seed_email':ADDRESS},True,True)
            engine=Engine(store,'s',Path(folder)/'cache','offline',disabled=('handle',))
            urls=['https://dev.to/syntheticroot','https://medium.com/@syntheticbranch','https://keybase.io/syntheticleaf','https://gitlab.com/syntheticlast']
            for i,url in enumerate(urls):
                body=('Contact '+ADDRESS if i==0 else 'Synthetic public profile')
                if i+1<len(urls):body+='<a href="'+urls[i+1]+'">Published profile link</a>'
                response=Response(url,200,body,{'content-type':'text/html'},STAMP,'ok')
                links=[(urls[i+1],'Published profile link',False)] if i+1<len(urls) else []
                engine.pages[url]=Page(url,response,name='Unrelated Name',text='Synthetic public profile',links=links)
            node=engine.add(urls[0],engine.root,'email',engine.pages[urls[0]].response,'Contact '+ADDRESS,0,
                connection={'email_seed_sha256':engine.email_privacy.sha256},observation_type='email_in_public_page')
            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=lambda url:engine.pages[url])):
                asyncio.run(engine.async_public_identifier_expansion())
            self.assertEqual(engine.nodes[urls[3]].hop,3)
            self.assertTrue(engine.nodes[urls[0]].expanded)
            self.assertTrue(any(r.get('reason')=='Three-wave expansion cap' for r in engine.expansion_queue))
            self.assertTrue(all(n.operator_decision!='approved' for n in engine.nodes.values()))


if __name__=='__main__':unittest.main()
