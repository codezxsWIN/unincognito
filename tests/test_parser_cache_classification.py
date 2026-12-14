"""Synthetic cache regression tests; no real network or live acceptance claim."""
import hashlib,json,tempfile,unittest
from unittest.mock import AsyncMock,patch
from urllib.robotparser import RobotFileParser
from unincognito.model import now
from unincognito.net import Response,Transport
from unincognito.providers import Providers
from unincognito.registry_adapters import HASHNODE_PROFILE_QUERY


class ParserCacheClassificationTests(unittest.TestCase):
    def test_graphql_rate_error_preserves_http_receipt_and_blocks_cross_process_retry(self):
        body=json.dumps(dict(query=HASHNODE_PROFILE_QUERY,variables={'username':'syntheticuser'}),sort_keys=True,separators=(',',':')).encode()
        endpoint='https://gql-beta.hashnode.com/#request-sha256='+hashlib.sha256(body).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live');stamp=now()
            response=Response(endpoint,200,json.dumps({'errors':[{'extensions':{'code':'RATE_LIMITED'}}]}),{'content-type':'application/json'},stamp,'ok',request_body=body.decode())
            net.put(response)
            with patch('unincognito.net.check_public',side_effect=AssertionError('Cached case attempted DNS')):
                page=Providers(net).profile('https://hashnode.com/@syntheticuser')
            saved=net.cached(endpoint)
            self.assertEqual(page.response.state,'rate_limited');self.assertEqual(saved.state,'rate_limited')
            self.assertEqual(saved.status,200);self.assertEqual(saved.body_hash,response.body_hash);self.assertEqual(saved.fetched_at,stamp)
            fresh=Transport(folder,'live');self.assertGreater(fresh.cooldown_remaining('gql-beta.hashnode.com'),20)
            with patch('unincognito.net.check_public'),patch.object(fresh,'_request',AsyncMock(side_effect=AssertionError('Cooldown bypassed'))) as request:
                retry=Providers(fresh).profile('https://hashnode.com/@syntheticuser')
            request.assert_not_awaited();self.assertEqual(fresh.http_attempts,[])
            self.assertEqual(retry.response.status,0);self.assertEqual(retry.response.state,'rate_limited')
            self.assertEqual(fresh.cached(endpoint).status,200,'A local cooldown refusal must not replace the real receipt')

    def test_unbound_html_is_retried_in_live_mode_and_can_recover(self):
        url='https://linktr.ee/syntheticuser'
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live');net.put(Response(url,200,'<title>Generic landing page</title>',{'content-type':'text/html'},now(),'ok'))
            page=Providers(net).profile(url)
            self.assertEqual(page.response.state,'unknown');self.assertEqual(net.cached(url).state,'unknown')
            robots=RobotFileParser();robots.parse([]);net.robots['https://linktr.ee']=robots
            body=b'<title>syntheticuser</title><link rel="canonical" href="https://linktr.ee/syntheticuser">'
            with patch('unincognito.net.check_public'),patch.object(net,'_request',AsyncMock(return_value=(200,{'content-type':'text/html'},body))) as request:
                recovered=Providers(net).profile(url)
            request.assert_awaited_once();self.assertEqual(recovered.response.state,'ok');self.assertEqual(net.cached(url).state,'ok')

    def test_offline_replay_does_not_rewrite_receipt_metadata(self):
        from pathlib import Path
        url='https://linktr.ee/syntheticuser'
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');net.put(Response(url,200,'<title>Generic landing page</title>',{'content-type':'text/html'},now(),'ok'))
            before={path.relative_to(folder).as_posix():path.read_bytes() for path in Path(folder).rglob('*') if path.is_file()}
            self.assertEqual(Providers(net).profile(url).response.state,'unknown')
            after={path.relative_to(folder).as_posix():path.read_bytes() for path in Path(folder).rglob('*') if path.is_file()}
            self.assertEqual(before,after)
