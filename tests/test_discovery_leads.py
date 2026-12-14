import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from unincognito.engine import Engine, handle_search_match
from unincognito.model import Candidate, identity
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.providers import groq_results
from unincognito.store import Store


class DiscoveryLeadTests(unittest.TestCase):
    def test_native_people_search_retains_exact_published_anchor_as_unverified_lead(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            node=Candidate('https://github.com/exampleuser')
            search=Response('https://search.example.org',200,'search',{},'2026-01-01T00:00:00Z','ok')
            quote='<a href="/exampleuser">exampleuser</a>'
            native=Response('https://soundcloud.com/search/people?q=exampleuser',200,quote,{'content-type':'text/html'},'2026-01-01T00:01:00Z','ok')
            hits=[{'url':'https://soundcloud.com/exampleuser','title':'exampleuser','quote':quote},
                  {'url':'https://soundcloud.com/exampleuser.fake','title':'exampleuser','quote':'not in the response'}]
            async def absent(url):return Page(url,Response(url,404,'not found',{},'2026-01-01T00:00:00Z','absent'))
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(search,[]))), \
                 patch.object(engine.providers,'async_profile',AsyncMock(side_effect=absent)), \
                 patch('unincognito.native_search.soundcloud_people_search',AsyncMock(return_value=(native,hits))) as native_search:
                engine.probe_handle(node)
            native_search.assert_awaited_once_with(engine.providers,'exampleuser')
            edge=engine.nodes['https://soundcloud.com/exampleuser'].evidence[0]
            self.assertEqual((edge.source_url,edge.source_hash,edge.quote),(native.url,native.body_hash,quote))
            self.assertEqual(edge.observation_type,'native_platform_search')
            self.assertFalse(edge.hard)
            self.assertIn('ownership unverified',edge.detail)
            self.assertNotIn('https://soundcloud.com/exampleuser.fake',engine.nodes)

    def test_native_people_search_access_failure_is_recorded_without_absence(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            node=Candidate('https://github.com/exampleuser')
            search=Response('https://search.example.org',200,'search',{},'2026-01-01T00:00:00Z','ok')
            denied=Response('https://soundcloud.com/search/people?q=exampleuser',403,'denied',{},'2026-01-01T00:01:00Z','blocked')
            async def absent(url):return Page(url,Response(url,404,'not found',{},'2026-01-01T00:00:00Z','absent'))
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(search,[]))), \
                 patch.object(engine.providers,'async_profile',AsyncMock(side_effect=absent)), \
                 patch('unincognito.native_search.soundcloud_people_search',AsyncMock(return_value=(denied,[]))):
                engine.probe_handle(node)
            self.assertTrue(any('SoundCloud native people search' in note and 'blocked (HTTP 403)' in note and
                                'no absence conclusion' in note for note in engine.notes))
            self.assertEqual(engine.nodes,{})

    def test_search_retains_observed_separator_variant_as_unverified_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            node=Candidate('https://github.com/exampleuser')
            response=Response('https://search.example.org',200,'recorded search output',{},'2026-01-01T00:00:00Z','ok')
            target='https://medium.com/@exampleuser.code'
            hits=[{'url':target,'title':'Example User','description':'A public profile'}]
            async def absent(url):
                return Page(url,Response(url,404,'not found',{},'2026-01-01T00:00:00Z','absent'))
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,hits))), \
                 patch.object(engine.providers,'async_profile',AsyncMock(side_effect=absent)):
                engine.probe_handle(node)
            lead=engine.nodes[target]
            self.assertEqual(lead.fetch_url,target)
            self.assertEqual(lead.evidence[0].source_hash,response.body_hash)
            self.assertFalse(lead.evidence[0].hard)
            self.assertIn('variant',lead.evidence[0].detail)
            self.assertIn('ownership unverified',lead.evidence[0].detail)

    def test_variant_requires_an_actual_registered_profile_url(self):
        self.assertEqual(handle_search_match('exampleuser',{'url':'https://medium.com/@exampleuser.code','title':''}),'variant')
        self.assertIsNone(handle_search_match('exampleuser',{'url':'https://medium.com/@exampleuser.code/article-title','title':''}))
        self.assertIsNone(handle_search_match('exampleuser',{'url':'https://exampleuser.code/about','title':''}))
        self.assertIsNone(handle_search_match('exampleuser',{'url':'https://github.com/exampleuserother','title':''}))
        self.assertIsNone(handle_search_match('exampleuser',{'url':'https://example.org/page','title':'exampleuser.code'}))

    def test_wattpad_stories_are_not_account_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'db')
            store.confirm('self', 'Consenting Adult', {}, True, True)
            engine = Engine(store, 'self', Path(directory) / 'cache', 'offline')
            response = Response('https://search.example.org', 200, 'story', {}, '2026-01-01T00:00:00Z', 'ok')
            self.assertIsNone(engine.add('https://wattpad.com/story/123', engine.root, 'seed', response, 'Story', 0))

    def test_malformed_subsearch_does_not_erase_valid_executed_results(self):
        body = {'choices': [{'message': {'executed_tools': [
            {'type': 'browser_search', 'search_results': {'results': None}},
            {'type': 'browser_search', 'search_results': {'results': [
                {'url': 'https://wattpad.com/user/reader_42', 'title': 'Reader'}]}}
        ]}}]}
        response = Response('https://api.groq.com', 200, json.dumps(body), {}, '2026-01-01T00:00:00Z', 'ok')
        self.assertEqual(groq_results(response)[0]['url'], 'https://wattpad.com/user/reader_42')
        self.assertEqual(response.state, 'unknown')
        self.assertIn('incomplete search', response.note)

    def test_wattpad_profile_identity(self):
        self.assertEqual(identity('https://www.wattpad.com/user/reader_42'), ('wattpad', 'reader_42'))
        self.assertEqual(identity('https://wattpad.com/story/123')[0], 'web')

    def test_social_navigation_is_not_a_profile(self):
        self.assertEqual(identity('https://instagram.com/accounts')[0], 'web')
        self.assertEqual(identity('https://instagram.com/reader_42'), ('instagram', 'reader_42'))

    def test_handle_search_retains_other_app_leads_during_slug_probes(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'db')
            store.confirm('self', 'Consenting Adult', {}, True, True)
            engine = Engine(store, 'self', Path(directory) / 'cache', 'offline')
            node = Candidate('https://linkedin.com/in/consenting-adult-123')
            response = Response('https://search.example.org', 200, 'recorded search output', {}, '2026-01-01T00:00:00Z', 'ok')
            target = 'https://wattpad.com/user/reader_42'
            async def absent(url):
                return Page(url,Response(url,404,'not found',{},'2026-01-01T00:00:00Z','absent'))
            with patch.object(engine.providers, 'async_search', AsyncMock(return_value=(response, [
                {'url': target, 'title': 'reader_42', 'description': 'Public profile mentions consenting-adult-123'}]))), \
                 patch.object(engine.providers, 'async_profile', AsyncMock(side_effect=absent)) as profile:
                engine.probe_handle(node)
            self.assertGreater(profile.await_count,30)
            lead = engine.nodes[target]
            self.assertEqual(lead.evidence[0].parent, node.url)
            self.assertEqual(lead.evidence[0].source_hash, response.body_hash)
            self.assertFalse(lead.evidence[0].hard)

    def test_rewritten_handle_result_without_literal_handle_is_not_a_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            node=Candidate('https://linkedin.com/in/consenting-adult-123')
            response=Response('https://search.example.org',200,'rewritten search',{},'2026-01-01T00:00:00Z','ok')
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,[
                {'url':'https://github.com/unrelatedalias','title':'Consenting Adult','description':'A namesake'}]))):
                engine.probe_handle(node)
            self.assertEqual(engine.nodes,{})

    def test_unconfirmed_email_search_hit_is_not_allowed_to_fan_out(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            source=Candidate('https://github.com/sourcealias')
            response=Response('https://search.example.org',200,'search',{},'2026-01-01T00:00:00Z','ok')
            child=engine.add('https://github.com/namesake',source.url,'seed',response,'Consenting Adult',1)
            page=Page(child.url,response,name='Consenting Adult',emails=[])
            with patch.object(engine,'async_search',AsyncMock(return_value=[child])), \
                 patch.object(engine,'async_inspect',AsyncMock(return_value=page)):
                import asyncio
                asyncio.run(engine.async_pivot_email('sample@example.org',source,response,'sample@example.org'))
            with patch.object(engine,'async_probe_handle',AsyncMock()) as probe:
                engine.expand(child,page)
            probe.assert_not_awaited()
            self.assertIn(child.url,engine.unconfirmed_email_targets)

    def test_outbound_wattpad_profile_is_followed_as_unverified_link(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'db')
            store.confirm('self', 'Consenting Adult', {}, True, True)
            engine = Engine(store, 'self', Path(directory) / 'cache', 'offline')
            node = Candidate('https://person.example.org')
            response = Response(node.url, 200, 'public HTML', {}, '2026-01-01T00:00:00Z', 'ok')
            target = 'https://wattpad.com/user/reader_42'
            engine.add_page_links(node, Page(node.url, response, links=[(target, 'Wattpad', False)]))
            self.assertIn(target, engine.nodes)
            self.assertFalse(engine.nodes[target].evidence[0].hard)

