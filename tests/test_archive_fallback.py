"""Offline synthetic CDX/archive parser tests; not a live acceptance claim."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
import httpx

from unincognito.archive_fallback import archive_fallback,cdx_url,select_capture
from unincognito.net import Response,Transport,run_sync
from unincognito.providers import Providers
from unincognito.providers import Page
from unincognito.engine import Engine
from unincognito.model import score
from unincognito.store import Store
from unincognito.platform_registry import platforms

PROFILE='https://github.com/syntheticuser'
STAMP='20200102030405'
ARCHIVE='https://web.archive.org/web/'+STAMP+'id_/'+PROFILE
HTML='''<link rel="canonical" href="https://github.com/syntheticuser">
<meta property="profile:username" content="syntheticuser">
<meta property="og:description" content="Synthetic archived profile">
<a rel="me" href="https://example.org/profile">My website</a>
<footer><a href="https://example.org/platform">Platform</a></footer>'''


class ArchiveFallbackTests(unittest.TestCase):
    def test_seed_expansion_adds_only_source_bound_historical_links(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db')
            store.confirm('self','Synthetic Adult',{'occupation':'Student'},True,True)
            engine=Engine(store,'self',root/'cache','offline',budget=200)
            original=Response(PROFILE,403,'denied',{},'2026-01-01T00:00:00Z','blocked')
            engine.net.put(Response(cdx_url(PROFILE),200,json.dumps(self.table()),{'content-type':'application/json'},'2026-01-01T00:01:00Z','ok'))
            captured=Response(ARCHIVE,200,HTML,{'content-type':'text/html'},'2026-01-01T00:02:00Z','ok',resolved_url=ARCHIVE)
            engine.net.put(captured)
            node=engine.add(PROFILE,engine.root,'seed',original,'Synthetic input',0);node.provided_seed=True
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(PROFILE,original))):
                page=run_sync(engine.async_inspect(node))
            with patch.object(engine,'async_read_profile_evidence',AsyncMock(return_value=(None,[]))), \
                 patch.object(engine,'async_probe_handle',AsyncMock()):
                run_sync(engine.async_expand(node,page))
            edge=engine.nodes['https://example.org/profile'].evidence[0]
            self.assertEqual((page.response.status,page.response.state,node.state),(403,'blocked','unknown'))
            self.assertEqual((edge.source_url,edge.source_hash,edge.fetched_at),(ARCHIVE,captured.body_hash,captured.fetched_at))
            self.assertIn(edge.quote,HTML)
            self.assertEqual(edge.observation_type,'historical_archive')
            self.assertFalse(edge.hard)
            self.assertIn('current source access and target ownership are unverified',edge.detail)
            self.assertNotIn('https://example.org/platform',engine.nodes)
            child=engine.nodes['https://example.org/profile']
            score(child,{node.url:1.0})
            family=child.calculation['families'][0]
            self.assertEqual((family['weight'],family['historical_discount'],family['contribution']),(3.0,0.5,1.5))
            self.assertEqual(child.calculation['hard_sources'],0)

    def test_historical_pivot_requires_context_and_an_unchanged_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db')
            store.confirm('self','Synthetic Adult',{'occupation':'Student'},True,True)
            engine=Engine(store,'self',root/'cache','offline',budget=200)
            original=Response(PROFILE,429,'rate limit',{},'2026-01-01T00:00:00Z','rate_limited')
            engine.net.put(Response(cdx_url(PROFILE),200,json.dumps(self.table()),{'content-type':'application/json'},'2026-01-01T00:01:00Z','ok'))
            engine.net.put(Response(ARCHIVE,200,HTML,{'content-type':'text/html'},'2026-01-01T00:02:00Z','ok',resolved_url=ARCHIVE))
            node=engine.add(PROFILE,engine.root,'seed',original,'Synthetic input',0)
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(PROFILE,original))):
                page=run_sync(engine.async_inspect(node))
            node.namesake_status='context_unavailable';engine.add_historical_links(node,page)
            self.assertNotIn('https://example.org/profile',engine.nodes)
            node.namesake_status='context_match'
            observation=engine.archive_observations[PROFILE]
            original_hash=observation['archive_hash'];observation['archive_hash']='0'*64
            engine.add_historical_links(node,page)
            self.assertNotIn('https://example.org/profile',engine.nodes)
            observation['archive_hash']=original_hash
            observation['links'].append({'url':'https://example.org/fabricated','quote':'quote not in archive','ownership_claim':False})
            engine.add_historical_links(node,page)
            self.assertIn('https://example.org/profile',engine.nodes)
            self.assertNotIn('https://example.org/fabricated',engine.nodes)

    def test_handle_probe_records_archive_and_keeps_429_ambiguous(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); store=Store(root/'db')
            store.confirm('self','Synthetic Adult',{'occupation':'Student','college':'Example College'},True,True)
            engine=Engine(store,'self',root/'cache','offline',budget=200)
            seed='https://github.com/seeduser'
            success=Response(seed,200,'Synthetic',{},'2026-01-01T00:00:00Z','ok')
            limited=Response(PROFILE,429,'Too many requests',{},'2026-01-01T00:00:00Z','rate_limited')
            engine.net.put(Response(cdx_url(PROFILE),200,json.dumps(self.table()),{'content-type':'application/json'},'2026-01-01T00:01:00Z','ok'))
            engine.net.put(Response(ARCHIVE,200,HTML,{'content-type':'text/html'},'2026-01-01T00:02:00Z','ok',resolved_url=ARCHIVE))
            node=engine.add(seed,engine.root,'seed',success,'Synthetic input',0)
            engine.pages[seed]=Page(seed,success)
            actual=next(p for p in platforms() if p.id=='github')
            platform=SimpleNamespace(id='github',targets=lambda handle:[PROFILE],match=actual.match,
                                     options=actual.options,case_sensitive=actual.case_sensitive,profile_url=actual.profile_url)
            with patch('unincognito.platform_registry.platforms',return_value=[platform]), \
                 patch.object(engine.providers,'async_search',AsyncMock(return_value=(success,[]))), \
                 patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(PROFILE,limited))):
                run_sync(engine.async_probe_handle(node))
            record=engine.platform_probes[0]
            self.assertEqual((record['state'],record['http_status']),('rate_limited',429))
            self.assertEqual(record['archive_fallback']['state'],'historical')
            self.assertEqual(record['archive_fallback']['original_status'],429)
            self.assertEqual(engine.result()['archive_observations'][0]['archive_url'],ARCHIVE)
            self.assertNotIn(PROFILE,engine.nodes)

    def test_engine_inspection_records_archive_without_changing_live_status(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); store=Store(root/'db')
            store.confirm('self','Synthetic Adult',{'occupation':'Student','college':'Example College'},True,True)
            engine=Engine(store,'self',root/'cache','offline',budget=200)
            original=Response(PROFILE,403,'denied',{},'2026-01-01T00:00:00Z','blocked')
            engine.net.put(Response(cdx_url(PROFILE),200,json.dumps(self.table()),{'content-type':'application/json'},'2026-01-01T00:01:00Z','ok'))
            engine.net.put(Response(ARCHIVE,200,HTML,{'content-type':'text/html'},'2026-01-01T00:02:00Z','ok',resolved_url=ARCHIVE))
            node=engine.add(PROFILE,engine.root,'seed',original,'Synthetic input',0)
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(PROFILE,original))):
                page=run_sync(engine.async_inspect(node))
                run_sync(engine.async_inspect(node))
            self.assertEqual((page.response.status,page.response.state,node.state),(403,'blocked','unknown'))
            record=engine.result()['archive_observations'][0]
            self.assertEqual((record['state'],record['original_status'],record['original_source_url']),('historical',403,PROFILE))
            self.assertEqual((record['archive_url'],record['capture_timestamp']),(ARCHIVE,STAMP))
            self.assertFalse(record['identity_claim']);self.assertFalse(record['links'][0]['ownership_claim'])
            self.assertEqual(len(engine.net.events),2)

    def check(self,index,body=HTML,status=403,index_status=200,capture_status=200):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            initial=Response(PROFILE,status,'Live response',{},'2026-01-01T00:00:00Z',
                             'blocked' if status==403 else 'rate_limited' if status==429 else 'ok')
            net.put(Response(cdx_url(PROFILE),index_status,json.dumps(index),{'content-type':'application/json'},
                             '2026-01-01T00:01:00Z','ok' if index_status==200 else 'rate_limited'))
            net.put(Response(ARCHIVE,capture_status,body,{'content-type':'text/html'},
                             '2026-01-01T00:02:00Z','ok' if capture_status==200 else 'blocked',resolved_url=ARCHIVE))
            before=(initial.status,initial.state,initial.body_hash,initial.body)
            result=run_sync(archive_fallback(Providers(net),PROFILE,initial))
            self.assertEqual(before,(initial.status,initial.state,initial.body_hash,initial.body))
            self.assertEqual(net.http_attempts,[])
            return result,net

    def table(self,original=PROFILE,stamp=STAMP):
        return [['timestamp','original','statuscode','mimetype'],[stamp,original,'200','text/html']]

    def test_exact_capture_is_historical_and_preserves_live_failure(self):
        for status in (403,429):
            with self.subTest(status=status):
                result,net=self.check(self.table(),status=status)
                self.assertEqual(result['state'],'historical')
                self.assertEqual(result['original_status'],status)
                self.assertEqual(result['capture_timestamp'],STAMP)
                self.assertEqual(result['archive_url'],ARCHIVE)
                self.assertEqual(result['fields']['og:description'],'Synthetic archived profile')
                self.assertEqual(result['links'][0]['url'],'https://example.org/profile')
                self.assertFalse(result['links'][0]['ownership_claim'])
                self.assertNotIn('Platform',str(result['links']))
                self.assertTrue(result['historical']);self.assertFalse(result['identity_claim'])
                self.assertEqual(len(net.events),2)

    def test_invalid_index_wrong_url_or_capture_metadata_is_never_a_match(self):
        for payload,state in (({},'malformed'),([], 'no_capture'),([['wrong']], 'malformed'),([[[]]],'malformed'),
                              (self.table('https://github.com/otheruser'),'no_capture'),
                              (self.table(stamp='20200230000000'),'no_capture')):
            with self.subTest(payload=payload):
                result,net=self.check(payload)
                self.assertEqual(result['state'],state);self.assertEqual(len(net.events),1)

    def test_html_must_bind_identity_and_failures_are_not_absence(self):
        for body in (HTML.replace(PROFILE,'https://github.com/otheruser'),
                     HTML.replace('content="syntheticuser"','content="otheruser"'),
                     '<title>Search result only</title>'):
            with self.subTest(body=body):self.assertEqual(self.check(self.table(),body)[0]['state'],'unbound')
        self.assertEqual(self.check(self.table(),index_status=429)[0]['state'],'unavailable')
        self.assertEqual(self.check(self.table(),capture_status=403)[0]['state'],'unavailable')
        result,net=self.check(self.table(),status=200)
        self.assertEqual(result['state'],'not_requested');self.assertEqual(net.events,[])

    def test_redirect_refusal_is_per_request_and_does_not_change_transport_policy(self):
        async def exercise():
            with tempfile.TemporaryDirectory() as folder:
                seen=[]
                def handler(request):
                    seen.append(str(request.url))
                    return httpx.Response(302,headers={'location':'https://foreign.example.org/private'})
                net=Transport(folder,'live',max_attempts=1)
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    net.client=client
                    with patch('unincognito.net.check_public'):
                        result=await net.async_get('https://web.archive.org/test',api=True,_no_redirects=True)
                self.assertEqual(seen,['https://web.archive.org/test'])
                self.assertEqual((result.status,result.state),(302,'blocked'))
                self.assertFalse(result.redirects[0]['followed'])
                self.assertTrue(net.follow_redirects)
        run_sync(exercise())

    def test_private_invalid_and_nonprofile_urls_never_query_the_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');providers=Providers(net)
            for url in ('http://127.0.0.1/private','https://user:password@example.org/',
                        'https://github.com/syntheticuser#fragment','https://example.org/unregistered'):
                with self.subTest(url=url):
                    original=Response(url,403,'denied',{},'2026-01-01T00:00:00Z','blocked')
                    result=run_sync(archive_fallback(providers,url,original))
                    self.assertIn(result['state'],('invalid_url','unsupported'))
            self.assertEqual(net.events,[]);self.assertEqual(net.http_attempts,[])
