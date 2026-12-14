"""One public-email pipeline for supplied and profile-published addresses."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlencode

from unincognito.engine import Engine
from unincognito.net import Response,search_url
from unincognito.store import Store

ADDRESS='published.alias@example.org'
STAMP='2026-01-01T00:00:00Z'


class UnifiedPublicEmailTests(unittest.TestCase):
    def prepare(self,directory,*,email_input=False):
        root=Path(directory);store=Store(root/'data')
        context={'occupation':'Student'}
        if email_input:context['seed_email']=ADDRESS
        store.confirm('s','Synthetic Person',context,True,True,self_owned=True)
        engine=Engine(store,'s',root/'cache','offline')
        def put(url,value,status=200):
            body=value if isinstance(value,str) else json.dumps(value)
            r=Response(url,status,body,{'content-type':'application/json'},STAMP,'ok' if status==200 else 'absent')
            engine.net.put(r);return r
        put(search_url('"'+ADDRESS+'"'),{'web':{'results':[]}})
        keyserver='https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':ADDRESS})
        put(keyserver,'No key',404)
        commit=dict(html_url='https://github.com/repository/project/commit/'+'a'*40,
                    commit={'author':{'email':ADDRESS}},
                    author={'login':'linkedalias','html_url':'https://github.com/linkedalias'})
        for role,items in (('author',[commit]),('committer',[])):
            put('https://api.github.com/search/commits?'+urlencode(
                {'q':role+'-email:"'+ADDRESS+'"','per_page':100,'page':1}),
                dict(items=items,total_count=len(items),incomplete_results=False))
        source=put('https://api.github.com/users/anchor',dict(login='anchor',email=ADDRESS))
        owner=engine.add('https://github.com/anchor',engine.root,'seed',source,source.body,0)
        owner.provided_seed=True
        return engine,owner,source

    def test_published_profile_email_runs_public_channels_in_the_same_graph(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory)
            self.assertIsNone(engine.identifier_seed)
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,source.body))
            self.assertEqual({c['channel'] for c in engine.email_channels},
                             {'gravatar','pgp_keyserver','public_commits'})
            self.assertTrue(all(c['email']==ADDRESS for c in engine.email_channels))
            self.assertTrue(all(c['discovery_source']['source_hash']==source.body_hash for c in engine.email_channels))
            target=engine.nodes['https://github.com/linkedalias']
            evidence=target.evidence[0]
            self.assertEqual((evidence.parent,evidence.mechanism),(owner.url,'email'))
            self.assertFalse(evidence.hard)
            self.assertEqual(evidence.strength_tier,'name_match_alone')
            self.assertIn(ADDRESS,evidence.quote)
            count=len(engine.net.events)
            asyncio.run(engine.async_pivot_email(ADDRESS.upper(),owner,source,source.body))
            self.assertEqual(len(engine.email_channels),3)
            self.assertEqual(len(engine.net.events),count)
            self.assertEqual(engine.net.used,0)

    def test_supplied_email_uses_the_same_channels_and_adds_public_mentions(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,_,_=self.prepare(directory,email_input=True)
            asyncio.run(engine.async_public_email_sources(ADDRESS))
            self.assertEqual({c['channel'] for c in engine.email_channels},
                             {'gravatar','pgp_keyserver','public_commits','public_mentions'})
            self.assertTrue(all(c['discovery_source']['type']=='operator_input' for c in engine.email_channels))

    def test_public_address_channels_run_before_search_destination_fetches(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory)
            target='https://github.com/search-lead'
            engine.net.put(Response(search_url('"'+ADDRESS+'"'),200,json.dumps({'web':{'results':[
                {'url':target,'title':'Synthetic Person'}]}}),{},STAMP,'ok'))
            native='https://api.github.com/users/search-lead'
            engine.net.put(Response(native,200,json.dumps(dict(login='search-lead',type='User',
                name='Synthetic Person',bio='Student',email=None,blog='')),{},STAMP,'ok'))
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,source.body))
            urls=[e['url'] for e in engine.net.events]
            channel_indices=[i for i,url in enumerate(urls) if 'keys.openpgp.org' in url or '-email%3A' in url]
            self.assertEqual(len(channel_indices),3)
            self.assertLess(max(channel_indices),urls.index(native))

    def test_continuation_retains_deduplication_without_repeating_source_queries(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory)
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,source.body))
            engine.nodes['https://github.com/linkedalias'].operator_decision='needs_review'
            saved=engine.result(final=True);saved['run_id']='saved'
            resumed=Engine(engine.store,'s',Path(directory)/'cache','offline',review_from=saved,approved_urls=[])
            before=list(resumed.net.events)
            asyncio.run(resumed.async_public_email_sources(ADDRESS.upper()))
            self.assertEqual(resumed.net.events,before)
            self.assertEqual(len(resumed.email_channels),3)
            self.assertEqual(resumed.result()['public_email_addresses_checked'],[ADDRESS])

    def test_budget_deferred_address_is_recorded_and_can_be_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory)
            engine.net.used=engine.net.budget
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,source.body))
            pivot=next(f for f in owner.facts if f.get('type')=='public_email_pivot')
            self.assertEqual(pivot['search_state'],'deferred')
            self.assertIn('budget',pivot['deferred_reason'].lower())
            self.assertNotIn(ADDRESS,engine.emails)
            self.assertNotIn(ADDRESS,engine.public_email_addresses_checked)
            self.assertEqual(engine.net.events,[])
            engine.net.used=0
            asyncio.run(engine.async_pivot_email(ADDRESS,owner,source,source.body))
            self.assertNotEqual(pivot['search_state'],'deferred')
            self.assertNotIn('deferred_reason',pivot)
            self.assertEqual(sum(f.get('type')=='public_email_pivot' for f in owner.facts),1)
            self.assertIn(ADDRESS,engine.public_email_addresses_checked)

    def test_all_published_addresses_from_a_seed_page_enter_the_same_pipeline(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'data')
            url='https://portfolio.example.org/about'
            store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True,
                          self_owned=True,seed_profiles=[url])
            engine=Engine(store,'s',root/'cache','offline',
                          disabled=('handle','crosslink','proof','domain'),use_prior_hints=False)
            addresses=[f'contact{i}@example.org' for i in range(7)]
            body='<title>Synthetic Person</title><p>Student</p>'+''.join(
                f'<a href="mailto:{address}">Contact</a>' for address in addresses)
            engine.net.put(Response(url,200,body,{'content-type':'text/html'},STAMP,'ok'))
            for address in addresses:
                engine.net.put(Response(search_url('"'+address+'"'),200,
                    json.dumps({'web':{'results':[]}}),{},STAMP,'ok'))
                for role in ('author','committer'):
                    endpoint='https://api.github.com/search/commits?'+urlencode(
                        {'q':role+'-email:"'+address+'"','per_page':100,'page':1})
                    engine.net.put(Response(endpoint,200,json.dumps(dict(items=[],total_count=0,
                        incomplete_results=False)),{'content-type':'application/json'},STAMP,'ok'))
                endpoint='https://keys.openpgp.org/pks/lookup?'+urlencode(
                    {'op':'index','options':'mr','search':address})
                engine.net.put(Response(endpoint,404,'No key',{},STAMP,'absent'))
            async def execute():
                await engine.async_seed()
                await engine.async_process_queue(seed_only=True,defer_handle_probes=True)
            asyncio.run(execute())
            self.assertEqual(sorted(engine.public_email_addresses_checked),addresses)
            self.assertEqual(len(engine.email_channels),21)
            self.assertEqual({c['email'] for c in engine.email_channels},set(addresses))
            self.assertEqual(engine.net.http_attempts,[])


if __name__=='__main__':unittest.main()
