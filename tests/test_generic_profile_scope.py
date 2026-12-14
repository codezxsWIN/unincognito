"""Synthetic cache receipts exercise the actual generic HTML parser, not live acceptance."""
import tempfile
import unittest
from unincognito.net import Response, Transport
from unincognito.providers import Providers

URL = 'https://reddit.com/user/syntheticuser'
HTML = '''<title>syntheticuser</title>
<meta property="profile:username" content="syntheticuser">
<link rel="canonical" href="https://reddit.com/user/syntheticuser">
<meta property="og:description" content="Public account description">
<footer>Someone Else, Example College, staff@example.org</footer>'''


class GenericProfileScopeTests(unittest.TestCase):
    def parse(self, body, status=200):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            response=Response(URL,status,body,{'content-type':'text/html'},
                              '2026-01-01T00:00:00Z',{200:'ok',403:'blocked',429:'rate_limited'}[status],resolved_url=URL)
            net.put(response)
            page=Providers(net).profile(URL)
            self.assertEqual(net.http_attempts,[])
            return page,response

    def test_page_chrome_is_not_account_biography_or_email(self):
        page,response=self.parse(HTML)
        self.assertEqual(page.response.state,'ok')
        self.assertEqual(page.text,'Public account description')
        self.assertEqual(page.emails,[])
        self.assertFalse(page.raw['context_is_biographical'])
        self.assertNotIn('Example College',page.raw['account_quote'])
        self.assertEqual(page.facts[0]['source_hash'],response.body_hash)
        self.assertEqual(page.facts[0]['value'],'Public account description')
        self.assertIn('staff@example.org',page.response.body)

    def test_conflicting_identity_metadata_is_unresolved(self):
        for extra in ('<meta property="og:url" content="https://reddit.com/user/other">',
                      '<meta property="profile:username" content="other">'):
            with self.subTest(extra=extra):
                page,_=self.parse(HTML+extra)
                self.assertEqual(page.response.state,'unknown')
                self.assertEqual(page.facts,[])

    def test_http_restrictions_remain_distinct(self):
        for status,state in ((403,'blocked'),(429,'rate_limited')):
            page,_=self.parse(HTML,status)
            self.assertEqual(page.response.state,state)
            self.assertEqual(page.facts,[])
