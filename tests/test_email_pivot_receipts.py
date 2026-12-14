"""Public pivot provenance using real offline transport and response parsers."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.net import Response,search_url
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'
ADDRESS='published.alias@example.org'


class EmailPivotReceiptTests(unittest.TestCase):
    def prepare(self,directory,disabled=()):
        root=Path(directory);store=Store(root/'db')
        store.enroll_digest('s','Synthetic Person',{'occupation':'Student','city':'Example'},'a'*64,
            'synthetic unit test',True,STAMP,synthetic=True,seed_profiles=['https://github.com/anchor'])
        engine=Engine(store,'s',root/'cache','offline',disabled=disabled)
        origin={'name':'Synthetic Person','email':ADDRESS,'date':STAMP}
        source=Response('https://api.github.com/search/commits?q=author%3Aanchor&per_page=100&page=1',200,
            json.dumps({'items':[{'commit':{'author':origin}}]}),{},STAMP,'ok')
        engine.net.put(source)
        owner=engine.add('https://github.com/anchor',engine.root,'seed',source,'Provided profile',0)
        owner.provided_seed=True
        target='https://github.com/quietforest';query='"'+ADDRESS+'"'
        results=Response(search_url(query),200,json.dumps({'web':{'results':[
            {'url':owner.url,'title':'Synthetic Person'}, {'url':target,'title':'Synthetic Person'}]}}),{},STAMP,'ok')
        engine.net.put(results)
        body=json.dumps(dict(login='quietforest',type='User',name='Synthetic Person',bio='Student in Example',
                             company=None,location='Example',blog='',email=None))
        destination=Response('https://api.github.com/users/quietforest',200,body,{},STAMP,'ok')
        engine.net.put(destination)
        return engine,owner,source,json.dumps(origin),results,destination,target

    def test_unconfirmed_email_search_keeps_its_mechanism_and_full_origin_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source,quote,search,destination,target=self.prepare(directory)
            with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted HTTP')):
                asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,quote))
            child=engine.nodes[target];edge=child.evidence[0]
            self.assertEqual((edge.mechanism,edge.parent,edge.source_url),('email',owner.url,search.url))
            self.assertFalse(edge.hard);self.assertFalse(edge.connection['destination_email_match'])
            self.assertEqual(edge.connection['pivot_source'],dict(email=ADDRESS,source_url=source.url,
                source_hash=source.body_hash,fetched_at=source.fetched_at,quote=quote))
            pivot=next(f for f in owner.facts if f.get('type')=='public_email_pivot')
            self.assertEqual(pivot['search_response']['source_hash'],search.body_hash)
            self.assertEqual(pivot['leads'],[dict(url=target,destination_state='ok',email_published_by_destination=False,
                destination_source_url=destination.url,destination_source_hash=destination.body_hash,destination_fetched_at=STAMP)])
            self.assertIn(target,engine.unconfirmed_email_targets)
            engine.recalculate()
            self.assertEqual(child.calculation['families'][0]['tier'],'search_result_plus_fetch_confirmation')
            self.assertEqual(child.calculation['families'][0]['weight'],1.5)
            self.assertEqual(child.calculation['hard_sources'],0)
            self.assertLessEqual(child.score,0.64)
            # Retaining the actual pivot channel must not strengthen an
            # unverified search result relative to the former seed label.
            email_support=child.score;edge.mechanism='seed';engine.recalculate()
            self.assertEqual(child.score,email_support)
            self.assertEqual(engine.net.http_attempts,[])

    def test_self_search_hit_does_not_create_a_loop_or_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source,quote,*_=self.prepare(directory)
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,quote))
            self.assertFalse(any(e.parent==e.target for node in engine.nodes.values() for e in node.evidence))
            self.assertTrue(any('source profile itself' in note for note in engine.notes))

    def test_disabled_email_does_not_run_or_record_a_pivot(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source,quote,*_=self.prepare(directory,('email',))
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,quote))
            self.assertFalse(owner.facts);self.assertFalse(engine.queries);self.assertFalse(engine.net.events)

    def test_all_search_paths_reject_source_profile_aliases_at_the_common_add_layer(self):
        for observation in ('search_provider_record','native_platform_search'):
            with self.subTest(observation=observation),tempfile.TemporaryDirectory() as directory:
                engine,owner,_,_,search,*_=self.prepare(directory)
                before=len(owner.evidence)
                result=engine.add('https://www.github.com/ANCHOR/',owner.url,'seed',search,
                    'Synthetic Person',1,observation_type=observation)
                self.assertIsNone(result);self.assertEqual(len(owner.evidence),before)
                self.assertTrue(any('source profile itself' in note for note in engine.notes))

    def test_query_limit_is_recorded_as_unattempted_not_no_match(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source,quote,*_=self.prepare(directory);engine.search_limit=0
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,quote))
            pivot=next(f for f in owner.facts if f.get('type')=='public_email_pivot')
            self.assertEqual(pivot['search_state'],'search_limit');self.assertEqual(pivot['leads'],[])
            self.assertNotIn('search_response',pivot)
            self.assertFalse(engine.net.http_attempts)
            self.assertEqual({c['channel'] for c in engine.email_channels},
                             {'gravatar','pgp_keyserver','public_commits'})
            self.assertFalse(any(e['url']==search_url('"'+ADDRESS+'"') for e in engine.net.events))
            self.assertTrue(any('Search query cap reached' in note for note in engine.notes))

    def test_blocked_destination_does_not_become_a_negative_email_match(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source,quote,_,destination,target=self.prepare(directory)
            engine.net.put(Response(destination.url,403,'Forbidden',{},STAMP,'blocked'))
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,quote))
            edge=engine.nodes[target].evidence[0]
            self.assertIsNone(edge.connection['destination_email_match'])
            pivot=next(f for f in owner.facts if f.get('type')=='public_email_pivot')
            self.assertIsNone(pivot['leads'][0]['email_published_by_destination'])
            self.assertNotEqual(pivot['leads'][0]['destination_state'],'absent')

    def test_destination_fetched_after_review_updates_the_original_pivot_receipt(self):
        for status, published, expected in ((200, None, False), (200, ADDRESS, True), (403, None, None)):
            with self.subTest(status=status,published=published), tempfile.TemporaryDirectory() as directory:
                engine,owner,source,quote,_,destination,target=self.prepare(directory)
                engine.review_flow=True
                asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,quote))
                saved=engine.result(final=True);saved['run_id']='email-review'
                resumed=Engine(engine.store,'s',Path(directory)/'cache','offline',
                               review_from=saved,approved_urls=[target])
                if published:
                    body=json.loads(destination.body);body['email']=published
                    resumed.net.put(Response(destination.url,200,json.dumps(body),{},STAMP,'ok'))
                if status==403:
                    resumed.net.put(Response(destination.url,403,'Forbidden',{},STAMP,'blocked'))
                with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted HTTP')):
                    page=asyncio.run(resumed.async_inspect(resumed.nodes[target]))
                evidence=resumed.nodes[target].evidence[0]
                self.assertIs(evidence.connection['destination_email_match'],expected)
                self.assertEqual(evidence.connection['destination_check']['source_hash'],page.response.body_hash)
                self.assertEqual(evidence.connection['destination_check']['source_url'],page.response.url)
                pivot=next(f for f in resumed.nodes[owner.url].facts if f.get('type')=='public_email_pivot')
                self.assertIs(pivot['leads'][0]['email_published_by_destination'],expected)
                self.assertEqual(pivot['leads'][0]['destination_source_hash'],page.response.body_hash)
                self.assertFalse(evidence.hard)
                self.assertEqual(resumed.net.used,0)
