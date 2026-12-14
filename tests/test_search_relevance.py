import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from unincognito.email_search import email_queries, fetch_page_evidence, search_queries
from unincognito.model import graph_dict
from unincognito.net import Response
from unincognito.providers import Providers
from unincognito.search_relevance import relevance_floor
from unincognito.wave2_search import discovered_candidates


SUBJECT = {'name': 'Example Adult', 'context': {'city': 'Thane', 'college': 'NMIMS', 'employer': 'Anix AI'}}
ADDRESS = 'subject@example.org'
STAMP = '2026-12-09T00:00:00+00:00'


class SearchRelevanceTests(unittest.IsolatedAsyncioTestCase):
    def test_context_queries_keep_literal_email_and_cover_each_anchor(self):
        queries = email_queries(ADDRESS, SUBJECT)
        self.assertEqual(queries[0], '"subject@example.org"')
        for anchor in ('Thane', 'NMIMS', 'Anix AI'):
            self.assertIn(f'"subject@example.org" "{anchor}" site:github.com', queries)
            self.assertIn(f'"subject" "{anchor}"', queries)
            self.assertIn(f'"Example Adult" "{anchor}"', queries)
        self.assertEqual(len(queries), len(set(queries)))

    async def test_saved_tavily_response_rejects_all_ten_unrelated_results(self):
        fixture = Path(__file__).resolve().parents[1] / 'artifacts/saas/original-live-failure/tavily-response-01.anonymized.json'
        data = json.loads(fixture.read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            net = SimpleNamespace(cache=Path(directory), mode='offline', exhaustion_reason=lambda: '',
                                  async_post_json=AsyncMock(return_value=Response('https://api.tavily.com/search', 200,
                                      json.dumps(data), {}, STAMP, 'ok')),
                                  async_get=AsyncMock(return_value=Response(data['results'][0]['url'], 200,
                                      '<p>'+data['results'][0]['content']+'</p>', {'content-type':'text/html'}, STAMP, 'ok')))
            provider = Providers(net, 'tavily')
            rows = await search_queries(['"subject@example.org"'], provider, address=ADDRESS, subject=SUBJECT)
            rejected = [row for row in rows if row.get('state') == 'low_relevance' or row.get('namesake_status') == 'possible_namesake']
            self.assertEqual(len(rejected), 10)
            self.assertEqual(sum(row.get('state') == 'low_relevance' for row in rejected), 9)
            self.assertFalse(any(row['type'] == 'email_in_public_page' for row in rows))
            self.assertEqual(discovered_candidates(rows), [])
            net.async_get.assert_awaited_once()
            graph = graph_dict({}, public_seed={'url':'subject:test','kind':'email_seed'}, public_evidence=rows)
            self.assertEqual(graph['edges'], [])
            self.assertTrue(any(node.get('namesake_status') == 'possible_namesake' for node in graph['nodes']))

    async def test_tavily_exact_match_and_hard_domain_scope_are_sent_as_parameters(self):
        with tempfile.TemporaryDirectory() as directory:
            net = SimpleNamespace(cache=Path(directory), mode='offline',
                                  async_post_json=AsyncMock(return_value=Response('https://api.tavily.com/search',200,
                                      '{"results":[]}',{},STAMP,'ok')))
            await Providers(net, 'tavily').async_search('"subject@example.org" "NMIMS" site:github.com')
            payload = net.async_post_json.await_args.args[1]
            self.assertTrue(payload['exact_match'])
            self.assertEqual(payload['include_domains'], ['github.com'])
            self.assertEqual(payload['include_domains_mode'], 'restrict')

    async def test_email_without_context_stays_possible_namesake_and_never_expands(self):
        for body in (f'<p>{ADDRESS} @another_alias</p>', f'<p>{ADDRESS} nothane</p>'):
            with self.subTest(body=body):
                response = Response('https://published.example/contact',200,body,{'content-type':'text/html'},STAMP,'ok')
                provider = SimpleNamespace(net=SimpleNamespace(async_get=AsyncMock(return_value=response),exhaustion_reason=lambda: ''))
                row = await fetch_page_evidence(response.url, provider, ADDRESS, subject=SUBJECT)
                self.assertEqual(row['type'], 'email_public_page_possible_namesake')
                self.assertEqual(row['namesake_status'], 'possible_namesake')
                self.assertEqual(row['context_tokens_found'], [])
                self.assertEqual(discovered_candidates([row]), [])

    async def test_email_and_context_emit_evidence_with_published_alias(self):
        body = f'<p>NMIMS student: {ADDRESS}, find @another_alias</p>'
        response = Response('https://published.example/contact',200,body,{'content-type':'text/html'},STAMP,'ok')
        provider = SimpleNamespace(net=SimpleNamespace(async_get=AsyncMock(return_value=response),exhaustion_reason=lambda: ''))
        row = await fetch_page_evidence(response.url, provider, ADDRESS, subject=SUBJECT)
        self.assertEqual(row['type'], 'email_in_public_page')
        self.assertEqual(row['context_tokens_found'], ['nmims'])
        self.assertIn(ADDRESS, row['quote'])
        self.assertIn('another_alias', [entry['handle'] for entry in discovered_candidates([row])])

    def test_score_floor_is_configurable_and_rejects_invalid_configuration(self):
        self.assertEqual(relevance_floor(0.25), 0.25)
        with patch.dict('os.environ', {'UNINCOGNITO_MIN_RELEVANCE':'0.3'}):
            self.assertEqual(relevance_floor(), 0.3)
        for value in ('nan', 'inf', -1, 1.1, 'secret-looking-invalid'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '^UNINCOGNITO_MIN_RELEVANCE'):
                relevance_floor(value)
