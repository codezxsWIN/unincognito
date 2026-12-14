import tempfile
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from unincognito.net import Response,Transport


class OfflineAccessPolicyTests(unittest.TestCase):
    def test_unconfigured_authenticated_probes_are_explicit_but_saved_responses_need_no_secret(self):
        endpoints=['https://api.x.com/2/users/by/username/example?user.fields=description',
                   'https://api.twitch.tv/helix/users?login=example']
        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint),tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{},clear=True):
                net=Transport(directory,'offline')
                result=net.get(endpoint,api=True)
                self.assertEqual(result.state,'blocked');self.assertIn('BLOCKED-AUTH',result.note)
                self.assertNotIn('Offline receipt missing',result.note)
                net.put(Response(endpoint,200,'{"profile":"recorded"}',{},'2026-01-01T00:00:00Z','ok'))
                self.assertEqual(net.get(endpoint,api=True).state,'ok')
                self.assertEqual(net.http_attempts,[])

    def test_saved_robots_denial_stays_blocked_with_its_source_and_no_http_request(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            policy=Response('https://example.org/robots.txt',200,'User-agent: *\nDisallow: /profile/',{},'2026-01-01T00:00:00Z','ok')
            net.put(policy)
            with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted HTTP')):
                result=net.get('https://example.org/profile/alias')
            self.assertEqual((result.state,result.status),('blocked',0))
            self.assertIn(policy.body_hash,result.note)
            self.assertNotIn('Offline receipt missing',result.note)
            self.assertEqual(net.http_attempts,[])
            self.assertTrue(net.events[-1]['cached'])
            self.assertEqual(net.cached(result.url).state,'blocked')
            self.assertTrue(any(e['body_hash']==policy.body_hash for e in net.events))

    def test_derived_policy_replay_is_deterministic_and_does_not_write_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            policy=Response('https://example.org/robots.txt',200,'User-agent: *\nDisallow: /profile/',{},'2026-01-01T00:00:00Z','ok')
            net.put(policy)
            def corpus():return {str(p.relative_to(directory)):p.read_bytes() for p in Path(directory).rglob('*') if p.is_file()}
            original=corpus()
            first=net.get('https://example.org/profile/alias')
            second=Transport(directory,'offline').get(first.url)
            self.assertEqual(corpus(),original)
            self.assertEqual(first.fetched_at,policy.fetched_at)
            self.assertEqual((first.status,first.state,first.note,first.fetched_at),
                             (second.status,second.state,second.note,second.fetched_at))

    def test_failed_robots_fetch_stays_unknown_without_becoming_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            net.put(Response('https://example.org/robots.txt',403,'Forbidden',{},'2026-01-01T00:00:00Z','blocked'))
            result=net.get('https://example.org/profile/alias')
            self.assertEqual((result.state,result.status),('unknown',0))
            self.assertIn('robots.txt inaccessible',result.note)
            self.assertEqual(net.http_attempts,[])

    def test_allowed_or_unrecorded_policy_does_not_invent_a_page_response(self):
        for status,body,state in [(200,'User-agent: *\nAllow: /','ok'),(404,'Not found','absent'),(0,'','unknown')]:
            with self.subTest(status=status),tempfile.TemporaryDirectory() as directory:
                net=Transport(directory,'offline')
                if status:net.put(Response('https://example.org/robots.txt',status,body,{},'2026-01-01T00:00:00Z',state))
                result=net.get('https://example.org/profile/alias')
                self.assertEqual(result.state,'unknown')
                self.assertIn('Offline receipt missing',result.note)
                self.assertEqual(net.http_attempts,[])
