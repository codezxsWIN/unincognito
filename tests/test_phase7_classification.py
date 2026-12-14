import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from unincognito.engine import Engine
from unincognito.net import Response, Transport, state_for
from unincognito.platform_registry import platforms, fetch
from unincognito.providers import Providers, Page
from unincognito.registry_adapters import hashnode_profile
from unincognito.store import Store


class ClassificationTests(unittest.TestCase):
    def test_unavailable_absent_and_empty_pages_are_never_fetch_confirmed(self):
        platform=next(p for p in platforms() if p.id=='github')
        cases=[(0,'unknown','','',False), (404,'absent','Not found','',False),
               (403,'blocked','Forbidden','',False), (200,'unknown','{}','',False),
               (200,'ok','   ','',False), (200,'ok','profile','',True),
               (200,'ok','profile','maintainer record',False)]
        for status,state,body,unfetched,expected in cases:
            with self.subTest(status=status,state=state,body=body,unfetched=unfetched):
                response=Response(platform.endpoint('example'),status,body,{},'2026-01-01T00:00:00Z',state)
                page=Page(platform.target('example'),response,
                          raw={'profile_fetch_confirmed':False} if unfetched else {})
                providers=SimpleNamespace(net=SimpleNamespace(minimum_intervals={},mode='offline'))
                with patch('unincognito.registry_adapters.'+platform.adapter,AsyncMock(return_value=page)):
                    result=asyncio.run(fetch(providers,platform,page.url,'example'))
                self.assertIs(result.raw['profile_fetch_confirmed'],expected)
                self.assertIs(result.raw['registry_observation']['profile_fetch_confirmed'],expected)

    def test_hashnode_only_exact_user_not_found_is_absent(self):
        platform=next(p for p in platforms() if p.id=='hashnode')
        error={'message':'User not found','extensions':{'code':'NOT_FOUND'},'path':['user']}
        payloads=[({'errors':[error],'data':{'user':None}},'absent'),
                  ({'errors':[dict(error,path=['other'])],'data':{'user':None}},'unknown'),
                  ({'errors':[error],'data':{'user':{'username':'someone'}}},'unknown'),
                  ({'errors':[error,error],'data':{'user':None}},'unknown')]
        for payload,expected in payloads:
            with self.subTest(payload=payload):
                response=Response(platform.probe_endpoint,200,json.dumps(payload),{},'2026-01-01T00:00:00Z','ok')
                net=SimpleNamespace(async_post_json=AsyncMock(return_value=response),mode='offline')
                page=asyncio.run(hashnode_profile(SimpleNamespace(net=net),platform,'https://hashnode.com/@synthetic','synthetic'))
                self.assertEqual(page.response.state,expected)
                self.assertEqual(page.raw.get('definitive_absence',False),expected=='absent')
    def test_bluesky_exact_not_found_is_absent_but_other_400_is_unknown(self):
        platform=next(p for p in platforms() if p.id=='bluesky')
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            for handle,body in [('missing','{"error":"InvalidRequest","message":"Profile not found"}'),
                                ('invalid','{"error":"InvalidRequest","message":"Invalid actor"}')]:
                net.put(Response(platform.endpoint(handle),400,body,{},'2026-01-01T00:00:00Z','unknown'))
            self.assertEqual(Providers(net).profile(platform.target('missing')).response.state,'absent')
            self.assertEqual(Providers(net).profile(platform.target('invalid')).response.state,'unknown')

    def test_hackernews_uses_raw_username_without_at_sign(self):
        p=next(p for p in platforms() if p.id=='hackernews')
        self.assertIn('/user/Plain-7.json',p.endpoint('Plain-7'))
        self.assertIsNone(p.target('@Plain-7'))

    def test_robots_denial_has_explicit_matrix_label(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db');store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True)
            engine=Engine(store,'s',root/'cache','offline')
            engine.wave_probe_queue=[dict(handle='example',parent='https://github.com/example',wave=2)]
            engine.platform_probes=[dict(handle='example',parent='https://github.com/example',platform='reddit',
                                         state='blocked',http_status=0,note='robots.txt disallows this URL')]
            row=next(r for r in engine.coverage_matrix() if r['platform']=='reddit')
            self.assertEqual(row['result'],'blocked_by_robots')

    def test_empty_200_is_unknown_and_content_200_is_ok(self):
        self.assertEqual(state_for(200,'  ',{'content-type':'text/html'}),'unknown')
        self.assertEqual(state_for(200,'<title>Profile</title>',{'content-type':'text/html'}),'ok')

    def test_generic_steam_200_is_not_profile_confirmation(self):
        p=next(p for p in platforms() if p.id=='steam')
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url=p.target('example')
            net.put(Response(url+'?xml=1',200,'<html>Generic page</html>',{'content-type':'text/html'},'2026-01-01T00:00:00Z','ok'))
            self.assertEqual(Providers(net).profile(url).response.state,'unknown')

    def test_pypi_http_200_is_a_challenge_not_a_profile(self):
        html='<html><head><title>Client Challenge</title></head><body>Challenge</body></html>'
        self.assertEqual(state_for(200,html,{'content-type':'text/html'}),'challenge')

if __name__=='__main__':unittest.main()
