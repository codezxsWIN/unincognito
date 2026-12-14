"""Synthetic query-planning/cache tests, not live provider acceptance."""
import asyncio,json,tempfile,unittest
from pathlib import Path
from unincognito.engine import Engine
from unincognito.net import Response,search_url
from unincognito.providers import Page
from unincognito.model import canonical,identity
from unincognito.store import Store

class SeedNameSearchTests(unittest.TestCase):
    def test_country_linkedin_profile_aliases_share_identity_but_resources_do_not(self):
        for host in ('in.linkedin.com','ca.linkedin.com','uk.linkedin.com'):
            with self.subTest(host=host):
                self.assertEqual(canonical('https://'+host+'/in/synthetic-adult-123?trk=search'),'https://linkedin.com/in/synthetic-adult-123')
                self.assertEqual(identity('https://'+host+'/in/synthetic-adult-123'),('linkedin','synthetic-adult-123'))
        self.assertEqual(canonical('https://in.linkedin.com/jobs/view/123'),'https://in.linkedin.com/jobs/view/123')
        self.assertEqual(identity('https://in.linkedin.com.evil.example/in/synthetic-adult-123')[0],'web')

    def prepare(self,folder,context=None):
        root=Path(folder);store=Store(root/'db');url='https://github.com/ownedalias'
        store.confirm('self',url,context or {'occupation':'Student'},True,True,seed_profiles=[url])
        engine=Engine(store,'self',root/'cache','offline')
        response=Response('https://api.github.com/users/ownedalias',200,'{"name":"Synthetic Adult"}',{},'2026-11-17T00:00:00+00:00','ok')
        node=engine.add(url,engine.root,'seed',response,'Synthetic Adult',0);node.provided_seed=True
        engine.pages[url]=Page(url,response,name='Synthetic Adult')
        return engine,node

    def put(self,engine,query,hits):
        engine.net.put(Response(search_url(query),200,json.dumps({'web':{'results':hits}}),
            {'content-type':'application/json'},'2026-11-17T00:00:00+00:00','ok'))

    def test_observed_seed_name_searches_parse_receipts_without_following_namesakes(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder)
            hits=[{'url':'https://gitlab.com/newalias','title':'Synthetic Adult - Student'},
                  {'url':seed.url,'title':'Synthetic Adult'},
                  {'url':'https://gitlab.com/unrelated','title':'Someone Else'}]
            queries=['"Synthetic Adult" "ownedalias"','"Synthetic Adult" "Student"']
            for query in queries:self.put(engine,query,hits)
            asyncio.run(engine.async_seed_name_search())
            self.assertEqual(engine.queries,set(queries));self.assertEqual(engine.subject['name'],seed.url)
            candidate=engine.nodes['https://gitlab.com/newalias']
            self.assertEqual(candidate.operator_decision,'needs_review')
            self.assertFalse(candidate.expanded);self.assertNotIn('https://gitlab.com/unrelated',engine.nodes)
            self.assertTrue(seed.provided_seed);self.assertEqual(seed.operator_decision,'')
            self.assertTrue(all(e.parent==engine.root and not e.hard for e in candidate.evidence))
            self.assertIn('Synthetic Adult',candidate.evidence[0].quote)
            self.assertEqual(engine.result(final=True)['state'],'awaiting-review')
            self.assertTrue(engine.result()['review_required'])
            self.assertEqual(engine.net.http_attempts,[])
            self.assertEqual(len(engine.net.events),2)
            self.assertTrue(all('api.search.brave.com' in event['url'] for event in engine.net.events))

    def test_empty_search_text_retains_url_without_inventing_a_quote(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder)
            query='"ownedalias"'
            url='https://gitlab.com/ownedalias'
            self.put(engine,query,[{'url':url,'title':'','description':''}])
            nodes=asyncio.run(engine.async_search(query,seed.url,'seed',1))
            evidence=nodes[0].evidence[0]
            self.assertEqual(evidence.quote,url)
            self.assertEqual(evidence.observation_type,'search_provider_record')
            self.assertIn('No snippet returned',evidence.detail)
            self.assertFalse(evidence.hard)
            self.assertEqual(engine.net.http_attempts,[])

    def test_context_queries_are_bounded_deduplicated_and_do_not_invent_a_name(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder,{'college':'Example College','city':'Example City','employer':'Example Employer'})
            queries=['"Synthetic Adult" "ownedalias"','"Synthetic Adult" "Example Employer"',
                     '"Synthetic Adult" "Example College"','"Synthetic Adult" "Example City"',
                     '"Synthetic Adult" "Example Employer" "Example College"',
                     '"Synthetic Adult" "Example Employer" "Example City"',
                     '"Synthetic Adult" "Example College" "Example City"']
            for query in queries:self.put(engine,query,[])
            asyncio.run(engine.async_seed_name_search());asyncio.run(engine.async_seed_name_search())
            self.assertEqual(engine.queries,set(queries));self.assertEqual(len(engine.net.events),7)
            engine.queries.clear();engine.pages[seed.url].name=''
            asyncio.run(engine.async_seed_name_search());self.assertEqual(engine.queries,set())

    def test_context_expansion_honors_remaining_global_search_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder,{'college':'Same Context','employer':'Same Context','city':'City'})
            engine.search_limit=14
            engine.queries={f'prior-{i}' for i in range(13)}
            query='"Synthetic Adult" "ownedalias"'
            self.put(engine,query,[])
            asyncio.run(engine.async_seed_name_search())
            self.assertEqual(len(engine.queries),14)
            self.assertIn(query,engine.queries)
            self.assertEqual(len(engine.net.events),1)

    def test_city_query_uses_supplied_role_without_narrowing_all_routes(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder,{'occupation':'Student','city':'Example City',
                                            'college':'Example College','employer':'Example Employer'})
            queries=['"Synthetic Adult" "ownedalias"','"Synthetic Adult" "Example Employer"',
                     '"Synthetic Adult" "Example College"','"Synthetic Adult" "Example City" "Student"',
                     '"Synthetic Adult" "Example Employer" "Example College"',
                     '"Synthetic Adult" "Example Employer" "Example City"',
                     '"Synthetic Adult" "Example College" "Example City"']
            for query in queries:self.put(engine,query,[])
            asyncio.run(engine.async_seed_name_search())
            self.assertEqual(engine.queries,set(queries))
            self.assertNotIn('"Synthetic Adult" "Example City"',engine.queries)
            self.assertEqual(len(engine.net.events),7)

    def test_inaccessible_seed_and_review_continuation_do_not_start_name_searches(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder)
            engine.pages[seed.url].response.state='blocked'
            asyncio.run(engine.async_seed_name_search());self.assertEqual(engine.net.events,[])
            engine.pages[seed.url].response.state='ok';engine.resuming_review=True
            asyncio.run(engine.async_seed_name_search());self.assertEqual(engine.net.events,[])

    def test_non_biographical_metadata_cannot_start_person_queries_or_context_scoring(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder,{'college':'Example College'})
            engine.subject['name']='Synthetic Adult'
            page=engine.pages[seed.url]
            page.raw['context_is_biographical']=False;page.text='Synthetic Adult at Example College'
            asyncio.run(engine.async_seed_name_search())
            asyncio.run(engine.async_inspect(seed))
            self.assertEqual(engine.queries,set());self.assertEqual(engine.net.events,[])
            self.assertFalse(any(e.mechanism=='context' for e in seed.evidence))

    def test_software_search_result_is_evidence_page_instead_of_account(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,seed=self.prepare(folder)
            query='"Synthetic Adult" "ownedalias"'
            url='https://marketplace.visualstudio.com/items?itemName=Example.Extension'
            self.put(engine,query,[{'url':url,'title':'Synthetic Adult extension listing'}])
            found=asyncio.run(engine.async_search(query,engine.root,'seed',0,name_hint='Synthetic Adult'))
            self.assertEqual(found,[]);self.assertNotIn(url,engine.nodes)
            page=engine.evidence_pages[url]
            self.assertEqual(page['kind'],'indexed_software_listing');self.assertFalse(page['destination_fetched'])
            self.assertIn('Synthetic Adult',page['quote']);self.assertEqual(page['queries'],[query])
