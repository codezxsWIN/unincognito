"""Retrieval orchestration uses real parsers and preserves ambiguous candidates."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlsplit

from unincognito.model import graph_dict, now
from unincognito.net import Response
from unincognito.providers import Providers
from unincognito.public_discovery import discover_by_identity, follow_seed_links, identity_queries
from unincognito.wave2_search import discovered_candidates


SUBJECT = dict(name='Example Adult', context=dict(city='Test Town', college='Example College'))
SEED = 'https://github.com/original-seed'
LINK = 'https://www.linkedin.com/in/example-adult-123/'


class PublicDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.calls = []
        self.documents = {}
        self.searches = []

        async def get(url, **kwargs):
            self.calls.append(url)
            status, body, content_type = self.documents.get(url, (404, {}, 'application/json'))
            return Response(url, status, json.dumps(body) if not isinstance(body, str) else body,
                            {'content-type': content_type}, now(), 'ok' if status == 200 else 'absent')

        net = SimpleNamespace(cache=Path(self.folder.name), mode='offline', minimum_intervals={}, async_get=AsyncMock(side_effect=get),
                              exhaustion_reason=Mock(return_value=''))
        self.providers = Providers(net, search_provider='tavily')

        async def search(query):
            self.searches.append(query)
            return Response('https://api.tavily.com/search', 200, '{}', {}, now(), 'ok'), []

        self.providers.async_search = AsyncMock(side_effect=search)
        self.engine = SimpleNamespace(subject=dict(SUBJECT, seed_profiles=[SEED]), providers=self.providers,
                                      net=net, emit_progress=Mock())
        self.state = dict(evidence=[dict(type='profile_published_link', parent_url=SEED,
            target_url=LINK, source_url='https://api.github.com/users/original-seed/social_accounts',
            source_hash='a'*64, quote=json.dumps({'provider':'linkedin','url':LINK}),
            fetched_at=now(), self_claim=True)])

    def put(self, url, data, content_type='application/json'):
        self.documents[url] = (200, data, content_type)

    def user(self, handle, **fields):
        self.put('https://api.github.com/users/'+handle,
                 dict(login=handle, type='User', name='Example Adult', **fields))

    def native_hits(self, *handles):
        from urllib.parse import urlencode
        self.put('https://api.github.com/search/users?'+urlencode(
            {'q':'"Example Adult" in:fullname','per_page':10}),
            dict(items=[dict(login=handle, html_url='https://github.com/'+handle, type='User')
                        for handle in handles]))
        self.put('https://gitlab.com/api/v4/users?'+urlencode({'search':'Example Adult','per_page':10}), [])

    async def test_native_name_search_discovers_alias_through_shared_published_link(self):
        self.native_hits('unrelated-looking-alias')
        self.user('unrelated-looking-alias', bio='Student')
        social = 'https://api.github.com/users/unrelated-looking-alias/social_accounts'
        self.put(social, [dict(provider='linkedin',url=LINK)])
        await discover_by_identity(self.engine, self.state)
        row = next(row for row in self.state['evidence'] if row.get('discovery_path')=='native_name_search')
        self.assertEqual(row['admission']['basis'], 'shared_published_profile_link')
        self.assertEqual(row['admission']['ownership'], 'unverified')
        self.assertTrue(row['page_hash'])
        self.assertEqual(row['admission']['matching_profile_declarations'][0]['source_url'], social)
        self.assertIn('unrelated-looking-alias', [row['handle'] for row in discovered_candidates(self.state['evidence'])])
        graph = graph_dict({},public_seed=dict(url=SEED,kind='public_profile'),public_evidence=self.state['evidence'])
        alias = next(node for node in graph['nodes'] if node['url'].endswith('/unrelated-looking-alias'))
        self.assertEqual(alias['namesake_status'],'published_link_candidate')
        self.assertTrue(any(edge['parent']==alias['url'] and edge['target']==LINK for edge in graph['edges']))

    async def test_name_only_candidate_visible_but_not_expanded_and_empty_native_channel_recorded(self):
        self.native_hits('namesake')
        self.user('namesake', bio='')
        await discover_by_identity(self.engine, self.state)
        row = next(row for row in self.state['evidence'] if row.get('discovery_path')=='native_name_search')
        self.assertEqual(row['admission']['status'], 'needs_context')
        self.assertNotIn('namesake', [row['handle'] for row in discovered_candidates(self.state['evidence'])])
        self.assertTrue(any(row.get('platform')=='gitlab' and row['state']=='no_results'
                            for row in self.state['evidence']))

    async def test_personal_hub_and_exact_platform_link_read_before_search_without_reconstruction(self):
        hub = 'https://example.org/about'
        target = 'https://github.com/published-alias'
        self.state['evidence'].append(dict(type='profile_published_link', parent_url=SEED, target_url=hub))
        self.put(hub, '<p>Find me <a rel="me" href="'+target+'">here</a></p>', 'text/html')
        self.user('published-alias', bio='Example College')
        await follow_seed_links(self.engine, self.state)
        self.assertEqual(self.calls[0],hub)
        self.assertIn('https://api.github.com/users/published-alias',self.calls)
        self.assertEqual(self.searches,[])
        entry = next(row for row in self.state['seed_link_queue'] if row['url']==target)
        self.assertEqual(entry['state'],'ok')
        self.assertTrue(any(row.get('page_url')==target and row.get('discovery_path')=='direct_published_url'
                            for row in self.state['evidence']))

    async def test_deep_repository_and_dependency_links_do_not_crawl_platform_navigation(self):
        self.engine.scan_profile='deep'
        self.state['repository_queue']=[dict(repository='original-seed/project',state='ok',source_url='https://api.github.com/repos/original-seed/project/readme')]
        self.state['evidence']=[dict(type='profile_published_link',target_url=SEED+'/project',parent_url=SEED,self_claim=False),
            dict(type='public_document_link',target_url='https://dependency.example.org/',parent_url=SEED+'/project/blob/main/README.md',self_claim=False)]
        self.put('https://dependency.example.org/','<p>Library documentation</p><a href="https://github.com/library-author">Author</a>','text/html')
        await follow_seed_links(self.engine,self.state)
        self.assertNotIn(SEED+'/project',self.calls)
        self.assertNotIn('https://github.com/library-author',self.calls)
        self.assertEqual(next(entry for entry in self.state['seed_link_queue'] if entry['url']==SEED+'/project')['state'],'covered_by_repository_api')
        self.assertFalse(any(row.get('type')=='profile_published_link' and row.get('target_url')=='https://github.com/library-author'
                             for row in self.state['evidence']))

    def test_queries_use_independent_name_context_anchors_and_seed_without_hardcoded_alias(self):
        queries = identity_queries(SUBJECT,handles=['original-seed'])
        self.assertEqual(queries,['"Example Adult" "Test Town"','"Example Adult" "Example College"',
                                  '"Example Adult" "original-seed"','"Example Adult"'])
        self.assertEqual(identity_queries(dict(name=SEED,context={}),[],['original-seed']),[])
        self.assertEqual(identity_queries(dict(name='Example',context=dict(college='Test College'))),
                         ['"Example" "Test College"','"Example"'])

    def test_name_seed_entry_uses_native_search_and_independent_context_queries(self):
        from unincognito.engine import Engine
        from unincognito.store import Store
        from urllib.parse import urlencode
        root=Path(self.folder.name)
        store=Store(root/'name-db')
        store.confirm('name-adult',SUBJECT['name'],dict(SUBJECT['context'],occupation='student'),True,True)
        engine=Engine(store,'name-adult',root/'name-receipts','offline',disabled=('handle',),use_prior_hints=False)
        documents={
            'https://api.github.com/search/users?'+urlencode({'q':'"Example Adult" in:fullname','per_page':10}):
                dict(items=[dict(login='discovered-by-name',type='User',html_url='https://github.com/discovered-by-name')]),
            'https://gitlab.com/api/v4/users?'+urlencode({'search':'Example Adult','per_page':10}):[],
            'https://api.github.com/users/discovered-by-name':dict(login='discovered-by-name',type='User',name=SUBJECT['name'],bio='Example College'),
        }
        for url,data in documents.items():
            engine.net.put(Response(url,200,json.dumps(data),{'content-type':'application/json'},now(),'ok'))
        result=engine.run()
        self.assertEqual(result['graph']['nodes'][0]['kind'],'name_seed')
        self.assertIn('https://github.com/discovered-by-name',[node['url'] for node in result['graph']['nodes']])
        self.assertEqual(result['identity_search_queries'],['"Example Adult" "Test Town"','"Example Adult" "Example College"','"Example Adult"'])
        self.assertEqual(result['native_discovery_queue'][0]['admission']['basis'],'name_and_specific_context')

    def test_unexecuted_or_negative_queries_cannot_create_orphan_handle_nodes(self):
        rows=[dict(type='email_search_budget_exhausted',parent_handle='unrelated-commenter',
                   query='"unrelated-commenter" site:github.com',state='budget_exhausted',fetched_at=now()),
              dict(type='email_search_no_results',parent_handle='another-commenter',
                   state='no_results',http_status=200,fetched_at=now())]
        graph=graph_dict({},public_seed=dict(url=SEED,kind='public_profile'),public_evidence=rows)
        self.assertEqual([node['url'] for node in graph['nodes']],[SEED])
        self.assertEqual(graph['edges'],[])

    def test_different_names_share_the_same_entry_pipeline_without_subject_state_leaking(self):
        from unincognito.engine import Engine
        from unincognito.store import Store
        from urllib.parse import urlencode
        names=['Priya Sen','Omar Hassan','Alex Kim','李 明','Noor']
        stages=[];root=Path(self.folder.name)/'shared-name-workspace';store=Store(root/'db')
        for index,name in enumerate(names):
            with self.subTest(name=name):
                subject_id='name-subject-'+str(index);context=dict(city='Test Town',college='Test College',occupation='student')
                store.confirm(subject_id,name,context,True,True)
                engine=Engine(store,subject_id,root/'cache','offline',disabled=('handle',))
                alias='independent-alias-'+str(index);url='https://github.com/'+alias
                documents={
                    'https://api.github.com/search/users?'+urlencode({'q':'"'+name+'" in:fullname','per_page':10}):
                        dict(items=[dict(login=alias,type='User',html_url=url)]),
                    'https://gitlab.com/api/v4/users?'+urlencode({'search':name,'per_page':10}):[],
                    'https://api.github.com/users/'+alias:dict(login=alias,type='User',name=name,bio='Student at Test College'),
                }
                for endpoint,data in documents.items():
                    engine.net.put(Response(endpoint,200,json.dumps(data),{'content-type':'application/json'},now(),'ok'))
                result=engine.run()
                self.assertEqual(result['subject_name'],name)
                self.assertEqual(result['operator_confirmations'],[])
                self.assertEqual(result['identity_search_queries'],['"'+name+'" "Test Town"','"'+name+'" "Test College"','"'+name+'"'])
                self.assertIn(url,[node['url'] for node in result['graph']['nodes']])
                self.assertFalse(any(other in query for other in names if other!=name for query in result['identity_search_queries']))
                stages.append((tuple(row['platform'] for row in result['email_discovery_evidence'] if row['type']=='native_search_results'),
                    result['native_discovery_queue'][0]['admission']['basis'],len(result['email_wave2_queue'])))
                if index==0:
                    store.save_run('first-person',subject_id,result)
                    store.review_account('first-person',url,'confirmed')
        self.assertEqual(stages,[stages[0]]*len(names))

    async def test_exhausted_native_queue_retains_every_unfetched_candidate(self):
        self.native_hits('first-alias','second-alias')
        self.engine.net.exhaustion_reason.side_effect = lambda: 'Request budget exhausted'
        await discover_by_identity(self.engine,self.state)
        self.assertEqual(len(self.state['native_discovery_queue']),2)
        self.assertTrue(all(row['state']=='budget_exhausted' for row in self.state['native_discovery_queue']))

    def test_engine_entry_runs_native_discovery_before_handle_expansion(self):
        from unincognito.engine import Engine
        from unincognito.store import Store
        from urllib.parse import urlencode
        root=Path(self.folder.name)
        store=Store(root/'db')
        store.confirm('adult',SUBJECT['name'],SUBJECT['context'],True,True,seed_profiles=[SEED])
        engine=Engine(store,'adult',root/'receipts','offline',disabled=('handle',),use_prior_hints=False)
        documents={
            'https://api.github.com/users/original-seed':dict(login='original-seed',type='User',name=SUBJECT['name'],bio='Example College'),
            'https://api.github.com/users/original-seed/social_accounts':[dict(provider='linkedin',url=LINK)],
            'https://api.github.com/search/users?'+urlencode({'q':'"Example Adult" in:fullname','per_page':10}):
                dict(items=[dict(login='unknown-alias',type='User',html_url='https://github.com/unknown-alias')]),
            'https://gitlab.com/api/v4/users?'+urlencode({'search':'Example Adult','per_page':10}):[],
            'https://api.github.com/users/unknown-alias':dict(login='unknown-alias',type='User',name=SUBJECT['name'],bio='Example College'),
        }
        for url,data in documents.items():
            engine.net.put(Response(url,200,json.dumps(data),{'content-type':'application/json'},now(),'ok'))
        result=engine.run()
        self.assertTrue(result['public_web_mode'])
        self.assertIn('https://github.com/unknown-alias',[node['url'] for node in result['graph']['nodes']])
        self.assertEqual(result['native_discovery_queue'][0]['admission']['basis'],'name_and_specific_context')
        self.assertTrue(result['seed_link_queue'])
        self.assertTrue(result['identity_search_queries'])
        self.assertTrue(all(entry['status']=='skipped_with_reason' for entry in result['email_wave2_queue']))
