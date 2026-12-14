import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,Transport
from unincognito.providers import Page
from unincognito.store import Store
from unincognito.model import canonical
from unincognito.providers import Providers


class SeedFanoutTests(unittest.TestCase):
    def test_youtube_binds_handle_to_channel_metadata_and_ignores_site_links(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://youtube.com/@examplealias'
            metadata={'title':'Example Adult','description':'My code https://github.com/ownedalias','externalId':'UC'+'a'*22,
                'vanityChannelUrl':'https://www.youtube.com/@examplealias','channelUrl':'https://www.youtube.com/channel/UC'+'a'*22}
            def receipt(record):
                body='<a href="https://x.com/youtube">YouTube</a><script>var ytInitialData = '+json.dumps({'metadata':{'channelMetadataRenderer':record}})+';</script>'
                net.put(Response(url,200,body,{'content-type':'text/html'},'2026-11-16','ok'))
            receipt(metadata);page=Providers(net).profile(url)
            self.assertEqual(page.response.state,'ok');self.assertEqual([x[0] for x in page.links],['https://github.com/ownedalias'])
            receipt(dict(metadata,vanityChannelUrl='https://youtube.com/@wrongalias'))
            self.assertEqual(Providers(net).profile(url).response.state,'unknown')

    def test_crates_api_binds_login_and_does_not_invent_github_link(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://crates.io/users/examplealias'
            endpoint='https://crates.io/api/v1/users/examplealias'
            data={'user':{'login':'examplealias','name':'Example Adult','id':42,'url':'https://github.com/anotheralias','github_username_matches':False}}
            net.put(Response(endpoint,200,json.dumps(data),{},'2026-11-16','ok'))
            page=Providers(net).profile(url)
            self.assertEqual(page.response.state,'ok');self.assertEqual(page.links,[])
            self.assertIn('"id": 42',page.raw['registry_observation']['quote'])
            data['user']['login']='wrongalias'
            net.put(Response(endpoint,200,json.dumps(data),{},'2026-11-16','ok'))
            self.assertEqual(Providers(net).profile(url).response.state,'unknown')

    def test_bound_identifier_is_used_when_optional_display_name_is_empty(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            net.put(Response('https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor=examplealias.bsky.social',200,
                json.dumps({'handle':'examplealias.bsky.social','displayName':''}),{},'2026-11-16','ok'))
            page=Providers(net).profile('https://bsky.app/profile/examplealias.bsky.social')
            self.assertEqual(page.name,'examplealias.bsky.social');self.assertEqual(page.response.state,'ok')

    def test_registered_www_profile_does_not_become_an_extra_hop(self):
        self.assertEqual(canonical('https://www.chess.com/member/examplealias'),canonical('https://chess.com/member/examplealias'))
        self.assertNotEqual(canonical('https://www.unregistered.example/path'),canonical('https://unregistered.example/path'))

    def test_generic_hosted_profile_does_not_attribute_site_footer_to_owner(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url='https://linktr.ee/examplealias'
            body='<title>examplealias (Example Adult)</title><link rel="canonical" href="'+url+'"><a href="https://x.com/docker">Visit our X page</a><a href="https://github.com/ownedalias" rel="me">My GitHub</a>'
            net.put(Response(url,200,body,{'content-type':'text/html'},'2026-11-16','ok'))
            page=Providers(net).profile(url)
            self.assertEqual(page.response.state,'ok')
            self.assertEqual([link[0] for link in page.links],['https://github.com/ownedalias'])

    def test_owned_seed_defaults_to_expansion_without_name_search(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'db')
            url='https://github.com/examplealias'
            store.confirm('self','Example Adult',{},True,True,self_owned=True,seed_profiles=[url])
            engine=Engine(store,'self',Path(folder)/'cache','live')
            self.assertFalse(engine.review_only)
            response=Response(url,200,'Profile',{},'2026-11-16','ok')
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(url,response))),patch.object(engine.providers,'async_discover',AsyncMock()) as discover,patch.object(engine.providers,'async_search',AsyncMock()) as search:
                asyncio.run(engine.async_seed())
            discover.assert_not_awaited();search.assert_not_awaited()
            self.assertEqual(list(engine.nodes),[url]);self.assertTrue(engine.nodes[url].provided_seed)
            self.assertTrue(engine.queue)

    def test_wire_attempts_record_retries_with_probe_context_and_no_headers(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,budget=3)
            async def run():
                token=net.request_context.set({'probe_id':'test','platform':'example'})
                try:return await net.async_get('https://example.org/profile',api=True)
                finally:net.request_context.reset(token)
            request=AsyncMock(side_effect=[(429,{'retry-after':'1'},b'limited'),(200,{'content-type':'application/json'},b'{"ok":true}')])
            with patch('unincognito.net.check_public'),patch('unincognito.net.asyncio.sleep',AsyncMock()),patch.object(net,'_request',request):
                response=asyncio.run(run())
            self.assertEqual(response.state,'ok')
            self.assertEqual([r['status'] for r in net.http_attempts],[429,200])
            self.assertTrue(all(r['platform']=='example' and r['probe_id']=='test' and r['fetched_at'] for r in net.http_attempts))
            self.assertTrue(all('headers' not in r for r in net.http_attempts))
