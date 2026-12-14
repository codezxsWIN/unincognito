import asyncio
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
import yaml
from unincognito import registry_adapters
from unincognito.engine import Engine
from unincognito.model import identity,source_family
from unincognito.net import Response,Transport
from unincognito.platform_registry import platforms,identify_profile,load_registry
from unincognito.providers import Providers,Page
from unincognito.store import Store


class RegistryTests(unittest.TestCase):
    def test_github_product_routes_are_not_profile_handles(self):
        github = next(platform for platform in platforms() if platform.id == 'github')
        for route in github.options['additional_reserved_handles']:
            with self.subTest(route=route):
                self.assertIsNone(identify_profile('https://github.com/' + route))
        self.assertIsNotNone(identify_profile('https://github.com/examplealias'))
        self.assertIsNotNone(identify_profile('https://dev.to/team'))

    def test_registry_routes_have_real_async_adapters_and_explicit_access_contracts(self):
        registry=platforms()
        self.assertGreaterEqual(len(registry),30)
        self.assertEqual(len({p.id for p in registry}),len(registry))
        for p in registry:
            with self.subTest(platform=p.id):
                self.assertTrue(inspect.iscoroutinefunction(getattr(registry_adapters,p.adapter,None)))
                self.assertTrue(p.legal_basis);self.assertTrue(p.auth_requirement)
                self.assertGreaterEqual(p.rate_limit_seconds,1)
                self.assertFalse(set(p.negative_codes)&{401,403,429})
                target=p.target('distinctalias')
                if target:self.assertEqual(p.match(target),'distinctalias.bsky.social' if p.id=='bluesky' else 'distinctalias')

    def test_observed_ids_and_subdomains_are_recognized_without_guessing_id_urls(self):
        self.assertEqual(identity('https://dev.to/distinctalias'),('devto','distinctalias'))
        self.assertEqual(identity('https://news.ycombinator.com/user?id=CaseSensitive'),('hackernews','CaseSensitive'))
        self.assertEqual(identity('https://distinctalias.bandcamp.com/'),('bandcamp','distinctalias'))
        self.assertEqual(identity('https://orcid.org/0000-0001-2345-678X'),('orcid','0000-0001-2345-678X'))
        self.assertIsNone(next(p for p in platforms() if p.id=='orcid').target('distinctalias'))
        self.assertEqual(identity('https://dev.to/distinctalias/article'),('web','dev.to'))
        self.assertIsNone(identify_profile('https://dev.to/login'))

    def test_source_families_merge_api_projection_and_profile(self):
        self.assertEqual(source_family('https://dev.to/api/users/by_username?url=DistinctAlias'),source_family('https://dev.to/DistinctAlias'))
        self.assertEqual(source_family('https://hacker-news.firebaseio.com/v0/user/CaseAlias.json'),source_family('https://news.ycombinator.com/user?id=CaseAlias'))

    def test_invalid_status_contract_is_refused(self):
        data={'version':1,'platforms':[dict(vars(platforms()[0]))]}
        data['platforms'][0]['negative_codes']=[403]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'bad.yaml';path.write_text(yaml.safe_dump(data))
            with self.assertRaisesRegex(ValueError,'absence'):load_registry(path)

    def profile(self,url,body,status=200,content_type='application/json',resolved_url=''):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline');providers=Providers(net,'brave')
            p,h=identify_profile(url)
            endpoint=url if p.adapter=='public_html' else p.endpoint(h)
            net.put(Response(endpoint,status,body,{'content-type':content_type},'2026-11-15T00:00:00+00:00',
                'ok' if status==200 else 'blocked' if status==403 else 'rate_limited' if status==429 else 'absent',resolved_url=resolved_url))
            return providers.profile(url),net.events

    def test_json_profile_records_public_fields_links_and_real_receipt(self):
        body=json.dumps({'username':'differentAlias','name':'Example Student','summary':'Student at Example University',
            'github_username':'codeAlias','website_url':'https://example.org','id':123})
        page,events=self.profile('https://dev.to/differentAlias',body)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Example Student')
        self.assertTrue(any(u=='https://github.com/codeAlias' for u,_,_ in page.links))
        observation=page.raw['registry_observation']
        self.assertIn('Example Student',observation['quote']);self.assertFalse(observation['identity_claim'])
        self.assertEqual(observation['source_url'],'https://dev.to/api/users/by_username?url=differentAlias')
        self.assertEqual(events[-1]['platform'],'devto')

    def test_wrong_identifier_empty_and_wrong_shape_are_not_found_profiles(self):
        for body in ('{"username":"other"}','{}','[]','not JSON'):
            with self.subTest(body=body):
                page,_=self.profile('https://dev.to/alias',body)
                self.assertNotEqual(page.response.state,'ok')
                self.assertNotEqual(page.response.state,'absent')

    def test_html_requires_account_bound_metadata_and_rejects_shell_or_login_redirect(self):
        url='https://letterboxd.com/distinctalias'
        for body,resolved in [('<title>Welcome to Letterboxd</title>',''),
            ('<title>distinctalias</title><link rel="canonical" href="https://letterboxd.com/distinctalias">','https://letterboxd.com/sign-in')]:
            page,_=self.profile(url,body,content_type='text/html',resolved_url=resolved)
            self.assertEqual(page.response.state,'unknown')
        body='<title>distinctalias · Letterboxd</title><link rel="canonical" href="https://letterboxd.com/distinctalias"><p>Example Student</p>'
        page,_=self.profile(url,body,content_type='text/html')
        self.assertEqual(page.response.state,'ok');self.assertIn('<link',page.raw['registry_observation']['quote'])

    def test_blocked_and_throttled_responses_never_mean_absent(self):
        for status,expected in ((403,'blocked'),(429,'rate_limited')):
            page,_=self.profile('https://dev.to/alias','{"error":"try later"}',status)
            self.assertEqual(page.response.state,expected)

    def test_known_host_aliases_cannot_bypass_profile_metadata_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            for url in ('https://twitter.com/alias','https://old.reddit.com/u/alias','https://youtube.com/@alias/about'):
                net.put(Response(url,200,'<title>Welcome to our site</title>',{'content-type':'text/html'},'2026-11-15','ok'))
                self.assertEqual(Providers(net,'brave').profile(url).response.state,'unknown')

    def test_hn_documented_null_differs_from_malformed_json(self):
        page,_=self.profile('https://news.ycombinator.com/user?id=Alias','null')
        self.assertEqual(page.response.state,'absent')
        page,_=self.profile('https://news.ycombinator.com/user?id=Alias','garbage')
        self.assertEqual(page.response.state,'malformed')

    def test_full_registry_fanout_survives_graph_node_limit_and_handle_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Example Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline',max_nodes=2)
            response=Response('https://api.github.com/users/distinctalias',200,'{"login":"distinctalias"}',{},'2026-11-15','ok')
            origin=engine.add('https://github.com/distinctalias',engine.root,'seed',response,'distinctalias',0)
            engine.pages[origin.url]=Page(origin.url,response)
            async def fetch(url):return Page(url,Response(url,403,'blocked',{},'2026-11-15','blocked'))
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,[]))),patch.object(engine.providers,'async_profile',AsyncMock(side_effect=fetch)) as profiles:
                engine.probe_handle(origin)
                self.assertGreater(profiles.await_count,35)
                self.assertEqual({r['platform'] for r in engine.platform_probes}|{'github'},{p.id for p in platforms()})
                count=profiles.await_count;engine.probe_handle(origin);self.assertEqual(profiles.await_count,count)
            self.assertEqual(len(engine.nodes),1)
            self.assertIsNotNone(engine.add('https://example.org',origin.url,'crosslink',response,'My website',1))
            self.assertEqual(len(engine.nodes),2)  # Real published leads still fit after every failed probe.
            self.assertTrue(any(r['state']=='not_applicable' for r in engine.platform_probes))
            self.assertEqual(engine.result()['platform_probes'],engine.platform_probes)

    def test_explicit_handle_probe_checks_registry_even_in_review_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Example Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline',review_only=True)
            response=Response('https://github.com/distinctalias',200,'distinctalias',{},'2026-11-15','ok')
            origin=engine.add(response.url,engine.root,'seed',response,'distinctalias',0)
            engine.pages[origin.url]=Page(origin.url,response)
            async def absent(url):
                return Page(url,Response(url,404,'not found',{},'2026-11-15','absent'))
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,[]))),patch.object(engine.providers,'async_profile',AsyncMock(side_effect=absent)) as profiles:
                engine.probe_handle(origin);self.assertGreater(profiles.await_count,35)
            self.assertGreater(len(engine.platform_probes),45)
            self.assertTrue(any(r['state']=='absent' for r in engine.platform_probes))
            self.assertTrue(all(not r.get('identity_claim') for r in engine.platform_probes))
