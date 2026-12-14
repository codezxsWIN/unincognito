"""Regression proof for the live page that crashed on a bare href attribute."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from unincognito.email_public import VisibleMailbox, mailbox_quote
from unincognito.email_search import fetch_page_evidence
from unincognito.net import Response
from unincognito.providers import ProfileHTML


class OptionalAttributeTests(unittest.IsolatedAsyncioTestCase):
    def test_missing_empty_disabled_and_bare_href_preserve_visible_and_mailto_text(self):
        parser = VisibleMailbox()
        parser.feed('<a>missing</a><a href="">empty</a><a disabled>disabled</a>'
                    '<a href>bare</a><a href="mailto:x@y">normal</a>')
        self.assertEqual(parser.parts, ['missing', 'empty', 'disabled', 'bare', 'mailto:x@y', 'normal'])

    def test_bare_metadata_and_rel_attributes_do_not_break_profile_field_parsing(self):
        parser = ProfileHTML('https://github.com/examplealias')
        parser.feed('<meta name><meta property><meta name="description" content>'
                    '<script type></script><a href>bare</a>'
                    '<a href="https://example.org" rel>Website</a>')
        self.assertEqual(parser.links[0][0], 'https://example.org')
        self.assertEqual(parser.description, '')

    def test_missing_body_or_content_type_does_not_invent_a_mailbox_quote(self):
        self.assertEqual(mailbox_quote(None, 'text/html', 'subject@example.org'), '')
        self.assertEqual(mailbox_quote('subject@example.org', None, 'subject@example.org'), '')

    async def test_fetch_with_bare_html_fields_returns_a_real_mailbox_quote(self):
        url = 'https://published.example/contact'
        body = ('<a>missing</a><a href="">empty</a><a disabled>disabled</a><a href>bare</a>'
                '<a href="mailto:subject%40example.org">Contact</a>')
        response = Response(url, 200, body, {'content-type': 'text/html'},
                            '2026-12-09T00:00:00+00:00', 'ok')
        providers = SimpleNamespace(net=SimpleNamespace(async_get=AsyncMock(return_value=response),
                                                        exhaustion_reason=lambda: ''))
        result = await fetch_page_evidence(url, providers, 'subject@example.org')
        self.assertEqual(result['type'], 'email_in_public_page')
        self.assertIn('subject@example.org', result['quote'])
        self.assertEqual(result['page_hash'], response.body_hash)
