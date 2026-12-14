"""Published email extraction; offline receipts exercise the real HTML parser."""
import base64
import json
import tempfile
import unittest

from unincognito.net import Response, Transport, run_sync
from unincognito.providers import Providers, published_emails

STAMP = '2026-01-01T00:00:00Z'


class PublishedEmailExtractionTests(unittest.TestCase):
    def test_mailto_recipients_are_decoded_without_collecting_query_fields(self):
        links = [('mailto:contact%2Bwork%40example.org,second@example.org?subject=ignore@example.net', '')]
        self.assertEqual(published_emails('Visible: visible@example.org', links),
                         ['contact+work@example.org', 'second@example.org', 'visible@example.org'])

    def test_other_urls_are_not_treated_as_mailto_recipients(self):
        self.assertEqual(published_emails('', [('https://example.org/?email=other@example.org', '')]), [])

    def test_markdown_mailto_url_can_publish_an_encoded_recipient(self):
        self.assertEqual(published_emails('[Contact](mailto:work%2Bpublic%40example.org?subject=ignore@example.net)'),
                         ['work+public@example.org'])

    def test_html_profile_keeps_mailto_only_recipients_and_more_than_five_addresses(self):
        with tempfile.TemporaryDirectory() as directory:
            net = Transport(directory, 'offline')
            url = 'https://portfolio.example.org/about'
            addresses = [f'contact{i}@example.org' for i in range(7)]
            body = '<title>Example Person</title><noscript><a href="mailto:hidden@example.org">Hidden</a></noscript>' + ''.join(
                f'<a href="mailto:{address.replace("@", "%40")}">Contact</a>' for address in addresses)
            net.put(Response(url, 200, body, {'content-type': 'text/html'}, STAMP, 'ok'))
            page = run_sync(Providers(net).async_profile(url))
            self.assertEqual(page.emails, addresses)
            self.assertTrue(all(quote in body for quote in page.raw['email_quotes'].values()))
            self.assertEqual(len(page.raw['email_quotes']), 7)
            self.assertEqual(net.http_attempts, [])

    def test_profile_readme_keeps_more_than_five_literal_addresses(self):
        with tempfile.TemporaryDirectory() as directory:
            net = Transport(directory, 'offline')
            addresses = [f'contact{i}@example.org' for i in range(7)]
            source = 'https://api.github.com/repos/example/example/readme'
            net.put(Response(source, 200, json.dumps({'encoding': 'base64',
                'content': base64.b64encode(' '.join(addresses).encode()).decode()}),
                {'content-type': 'application/json'}, STAMP, 'ok'))
            pages = run_sync(Providers(net).async_profile_content('example'))
            self.assertEqual(next(page for page in pages if page.response.url == source).emails, addresses)


if __name__ == '__main__':unittest.main()
