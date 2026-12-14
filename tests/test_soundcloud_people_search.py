"""Contract checks for public search leads; no account-ownership inference."""
import asyncio
import tempfile
import unittest
from unittest.mock import AsyncMock

from unincognito.native_search import soundcloud_people_search, soundcloud_people_url
from unincognito.net import Response, Transport
from unincognito.providers import Providers


QUERY = 'Synthetic Student'
URL = soundcloud_people_url(QUERY)
HTML = '''<!doctype html><html><head>
<link rel="canonical" href="https://soundcloud.com/search/people?q=Synthetic+Student">
</head><body>
<a href="/navigation-user">Unrelated navigation</a>
<noscript><ul><li><a href="/search/people">Search for People</a></li></ul>
<ul>
<li><h2><a href="/first-student">First &amp; Student</a></h2></li>
<li><h2><a href="https://soundcloud.com/second-student">Second Student</a></h2></li>
<li><h2><a href="/first-student">Duplicate</a></h2></li>
<li><h2><a href="https://evil.example/third-student">Outside</a></h2></li>
<li><h2><a href="https://soundcloud.com:bad/bad-port">Bad port</a></h2></li>
<li><h2><a href="https://[broken/invalid">Bad URL</a></h2></li>
<li><h2><a href="/first-student/track">Track not profile</a></h2></li>
<li><h2><a href="/first-student?tracking=1">Tracking URL</a></h2></li>
</ul></noscript></body></html>'''


class SoundCloudPeopleSearchTests(unittest.TestCase):
    def run_search(self, body=HTML, *, status=200, state='ok', headers=None, resolved_url=None):
        with tempfile.TemporaryDirectory() as folder:
            net = Transport(folder, mode='offline')
            response = Response(URL, status, body, headers or {'content-type': 'text/html; charset=utf-8'},
                                '2026-01-01T00:00:00Z', state)
            response.resolved_url = resolved_url or URL
            net.async_get = AsyncMock(return_value=response)
            result = asyncio.run(soundcloud_people_search(Providers(net), QUERY))
            net.async_get.assert_awaited_once_with(URL)
            return result

    def test_focal_server_rendered_hits_keep_actual_source_quotes(self):
        response, hits = self.run_search()
        self.assertEqual(response.state, 'ok')
        self.assertEqual([item['url'] for item in hits], [
            'https://soundcloud.com/first-student', 'https://soundcloud.com/second-student'])
        self.assertEqual(hits[0]['title'], 'First & Student')
        self.assertEqual(hits[0]['quote'], '<a href="/first-student">First &amp; Student</a>')
        self.assertIn(hits[0]['quote'], HTML)
        self.assertIn('unverified leads', response.note)

    def test_mismatched_canonical_or_redirect_does_not_bind_results(self):
        bad = HTML.replace('q=Synthetic+Student', 'q=Somebody+Else')
        for options in ({'body': bad}, {'resolved_url': 'https://soundcloud.com/search/people?q=Somebody+Else'}):
            with self.subTest(options=options):
                response, hits = self.run_search(**options)
                self.assertEqual(response.state, 'unknown')
                self.assertEqual(hits, [])

    def test_ambiguous_response_and_rate_limits_are_not_empty_search_results(self):
        for status, state in ((403, 'blocked'), (429, 'rate_limited')):
            with self.subTest(status=status):
                response, hits = self.run_search(status=status, state=state)
                self.assertEqual(response.state, state)
                self.assertEqual(response.status, status)
                self.assertEqual(hits, [])
        response, hits = self.run_search(headers={'content-type': 'application/json'})
        self.assertEqual(response.state, 'unknown')
        self.assertEqual(hits, [])

    def test_query_validation_precedes_network(self):
        for query in ('', '  ', 'x' * 121, None):
            with self.subTest(query=query), self.assertRaises(ValueError):
                soundcloud_people_url(query)


if __name__ == '__main__':
    unittest.main()
