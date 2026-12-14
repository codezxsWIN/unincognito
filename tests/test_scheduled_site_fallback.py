"""Scheduler integration uses real recorded-shape search parsing, not a mocked adapter."""
import asyncio,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from unincognito.engine import Engine
from unincognito.native_search import scoped_profile_query
from unincognito.net import Response,search_url
from unincognito.platform_registry import platforms
from unincognito.providers import Providers
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'

class ScheduledSiteFallbackTests(unittest.TestCase):
    def prepare(self,folder):
        root=Path(folder);store=Store(root/'db')
        store.confirm('s','Synthetic Person',{'city':'Example City','occupation':'Student'},True,True,seed_profiles=['https://github.com/synthetic'])
        engine=Engine(store,'s',root/'cache','offline',budget=100)
        engine.providers=Providers(engine.net,'brave')
        source=Response('https://github.com/synthetic',200,'Provided focal account',{},STAMP,'ok')
        seed=engine.add(source.url,engine.root,'seed',source,'Provided profile',0);seed.provided_seed=True
        return engine,seed,source

    def record_search(self,engine,platform,results,status=200):
        query=scoped_profile_query(platform,engine.subject)
        response=Response(search_url(query),status,json.dumps({'web':{'results':results}}),
                          {'content-type':'application/json'},STAMP,'ok' if status==200 else 'rate_limited')
        engine.net.put(response);return response

    def test_wave_two_executes_context_search_and_retains_unverified_non_seed_alias(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,_=self.prepare(folder)
            platform=next(p for p in platforms() if p.id=='linkedin')
            url='https://www.linkedin.com/in/unexpected.alias'
            response=self.record_search(engine,platform,[dict(url=url,title='Synthetic Person',description='Student at Example City'),
                dict(url='https://linkedin.com.evil.example/in/unexpected.alias',title='Synthetic Person'),
                dict(url='https://www.linkedin.com/posts/synthetic_123',title='Synthetic Person')])
            with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted HTTP')):
                asyncio.run(engine.async_probe_handle(seed,probes_only=True,platform_filter={'linkedin'}))
            child=next(n for n in engine.nodes.values() if n.url.endswith('/in/unexpected.alias'))
            self.assertIn('unverified_lead_from_search',child.labels)
            self.assertEqual(child.operator_decision,'needs_review');self.assertFalse(child.provided_seed)
            self.assertEqual(child.evidence[0].type,'unverified_lead_from_search');self.assertFalse(child.evidence[0].hard)
            self.assertEqual(child.evidence[0].source_hash,response.body_hash)
            self.assertEqual(child.evidence[0].parent,engine.root)
            self.assertEqual(len(engine.nodes),2)
            fallback=engine.result()['platform_searches']['linkedin']
            self.assertEqual(fallback['query'],'"Synthetic Person" "Example City" "Student" site:linkedin.com')
            self.assertEqual(fallback['lead_urls'],[url]);self.assertFalse(fallback['identity_claim'])
            row=next(r for r in engine.coverage_matrix() if r['platform']=='linkedin')
            self.assertEqual(row['result'],'unverified_lead_from_search');self.assertEqual(row['probe_state'],'skipped-by-kind')
            self.assertEqual(engine.net.http_attempts,[])

    def test_platform_subject_query_is_reused_across_discovered_handles(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,source=self.prepare(folder);platform=next(p for p in platforms() if p.id=='linkedin')
            self.record_search(engine,platform,[])
            other=engine.add('https://github.com/another-alias',seed.url,'crosslink',source,'Published reference',1)
            for node in (seed,other):asyncio.run(engine.async_probe_handle(node,probes_only=True,platform_filter={'linkedin'}))
            self.assertEqual(sum(e['url'].startswith('https://api.search.brave.com/') for e in engine.net.events),1)
            self.assertEqual(len(engine.platform_searches),1)
            self.assertEqual(engine.platform_searches['linkedin']['state'],'ok')
            self.assertEqual(engine.platform_searches['linkedin']['lead_urls'],[])

    def test_rate_limit_does_not_become_absence_or_a_search_lead(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,_=self.prepare(folder);platform=next(p for p in platforms() if p.id=='x')
            self.record_search(engine,platform,[dict(url='https://x.com/unexpected_alias',title='Synthetic Person')],429)
            asyncio.run(engine.async_probe_handle(seed,probes_only=True,platform_filter={'x'}))
            row=next(r for r in engine.coverage_matrix() if r['platform']=='x')
            self.assertEqual(row['result'],'rate_limited');self.assertEqual(row['http_status'],429)
            self.assertEqual(len(engine.nodes),1)

    def test_search_cannot_revive_an_explicitly_excluded_account(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,source=self.prepare(folder)
            platform=next(p for p in platforms() if p.id=='linkedin');url='https://www.linkedin.com/in/excluded-alias'
            rejected=engine.add(url,engine.root,'seed',source,'Earlier proposal',1)
            rejected.operator_decision='excluded';rejected.namesake_status='excluded'
            self.record_search(engine,platform,[dict(url=url,title='Synthetic Person')])
            asyncio.run(engine.async_probe_handle(seed,probes_only=True,platform_filter={'linkedin'}))
            self.assertEqual(rejected.operator_decision,'excluded');self.assertEqual(rejected.namesake_status,'excluded')
            engine.recalculate();self.assertEqual(rejected.score,0.0)

    def test_one_provider_limit_defers_other_sites_and_later_handles(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,_=self.prepare(folder)
            x=next(p for p in platforms() if p.id=='x');linkedin=next(p for p in platforms() if p.id=='linkedin')
            blocking=self.record_search(engine,x,[],429)
            self.record_search(engine,linkedin,[dict(url='https://linkedin.com/in/unexpected.alias',title='Synthetic Person')])
            asyncio.run(engine.async_skipped_platform_searches(seed,[x,linkedin]))
            asyncio.run(engine.async_skipped_platform_searches(seed,[linkedin]))
            deferred=engine.platform_searches['linkedin']
            self.assertEqual(deferred['state'],'rate_limited');self.assertEqual(deferred['http_status'],0)
            self.assertFalse(deferred['provider_call'])
            self.assertEqual(deferred['blocking_response']['source_hash'],blocking.body_hash)
            self.assertNotIn(deferred['query'],engine.queries)
            self.assertEqual([e['url'] for e in engine.net.events],[blocking.url])
            self.assertEqual(len(engine.nodes),1)

    def test_exhausted_budget_preserves_all_search_plans_without_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,_=self.prepare(folder);engine.net.used=engine.net.budget
            asyncio.run(engine.async_probe_handle(seed,probes_only=True,platform_filter={'linkedin','x','spotify','discord'}))
            self.assertEqual(set(engine.platform_searches),{'linkedin','x','spotify','discord'})
            self.assertTrue(all(item['state']=='budget_exhausted' for item in engine.platform_searches.values()))
            self.assertTrue(all(item['query'] for item in engine.platform_searches.values()))
            self.assertEqual(engine.net.http_attempts,[]);self.assertEqual(engine.net.used,100)

    def test_review_restores_a_deferred_search_with_original_budget_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed,_=self.prepare(folder)
            platform=next(p for p in platforms() if p.id=='linkedin')
            url='https://www.linkedin.com/in/unexpected.alias'
            self.record_search(engine,platform,[dict(url=url,title='Synthetic Person')])
            asyncio.run(engine.async_probe_handle(seed,probes_only=True,platform_filter={'linkedin'}))
            x=next(p for p in platforms() if p.id=='x');query=scoped_profile_query(x,engine.subject)
            engine.platform_searches['x']=dict(platform='x',query=query,state='budget_exhausted',reason='Previous acquisition cap',lead_urls=[])
            previous=dict(engine.result(final=True),run_id='synthetic-review')
            selected=next(n['url'] for n in previous['graph']['nodes'] if n.get('operator_decision')=='needs_review')
            resumed=Engine(engine.store,'s',Path(folder)/'cache','offline',review_from=previous,approved_urls=[selected])
            resumed.providers=Providers(resumed.net,'brave');self.record_search(resumed,x,[])
            asyncio.run(resumed.async_skipped_platform_searches(resumed.nodes['https://linkedin.com/in/unexpected.alias'],[x]))
            restored=resumed.platform_searches['x']
            self.assertEqual(restored['state'],'ok')
            self.assertEqual(restored['previous_attempts'][0]['state'],'budget_exhausted')
            self.assertEqual(resumed.request_limit,100);self.assertEqual(resumed.net.budget,100)
            self.assertEqual(resumed.net.http_attempts,[])
