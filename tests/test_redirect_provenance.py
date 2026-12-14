import tempfile
import unittest
from unittest.mock import patch
import httpx
from unincognito.net import Transport,Response
from unincognito.providers import Providers
from pathlib import Path
from unincognito.store import Store
from unincognito.engine import Engine

class RedirectProvenanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_returned_url_and_redirect_chain_bind_relative_profile_links(self):
        with tempfile.TemporaryDirectory() as directory:
            old='http://old.example.org/profile'
            final='https://new.example.org/u/Name?tab=links'
            def handler(request):
                if request.url.path=='/robots.txt':return httpx.Response(404)
                if request.url.host=='old.example.org':return httpx.Response(302,headers={'location':final})
                return httpx.Response(200,headers={'content-type':'text/html'},text='<title>Public profile</title><a rel="me" href="../links">My links</a>')
            net=Transport(directory,budget=8)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client=client
                with patch('unincognito.net.check_public'):
                    page=await Providers(net,'brave').async_profile(old)
            self.assertEqual(page.response.resolved_url,final)
            self.assertEqual(page.response.url,old)
            self.assertEqual(page.links[0][0],'https://new.example.org/links')
            self.assertEqual(page.response.redirects[0]['source_url'],old)
            self.assertEqual(page.response.redirects[0]['target_url'],final)
            self.assertTrue(page.response.redirects[0]['followed'])
            replay=Transport(directory,'offline').cached(old)
            self.assertEqual(replay.redirects,page.response.redirects)
            self.assertEqual(replay.resolved_url,final)
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'other-cache','offline')
            target=engine.add('https://github.com/publicAlias',engine.root,'seed',page.response,'Published link',0)
            self.assertEqual(target.evidence[0].group,final)

    async def test_refused_post_redirect_is_recorded_without_following(self):
        with tempfile.TemporaryDirectory() as directory:
            calls=[]
            def handler(request):
                calls.append(str(request.url));return httpx.Response(302,headers={'location':'https://other.example.org/collect'})
            net=Transport(directory)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client=client
                with patch('unincognito.net.check_public'):
                    response=await net.async_post_json('https://api.example.org/lookup',{'public':'request'})
            self.assertEqual(len(calls),1)
            self.assertEqual(response.state,'blocked')
            self.assertFalse(response.redirects[0]['followed'])
            self.assertEqual(response.resolved_url,'https://api.example.org/lookup')

    async def test_legacy_redirect_receipt_cannot_supply_an_unverified_link_base(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            net.put(Response('https://old.example.org',200,'<a href="/relative">link</a>',{'content-type':'text/html'},'2026-01-01','ok',note='Redirected to https://new.example.org/'))
            replay=net.cached('https://old.example.org')
            self.assertEqual(replay.state,'unknown')
            self.assertIn('refresh required',replay.note)
            page=await Providers(net,'brave').async_profile('https://old.example.org')
            self.assertEqual(page.links,[])
