"""Search-only expansion, durable pre-search queues, and bounded waves."""
import json
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from unincognito.net import Response
from unincognito.wave2_search import expand_handles


STAMP = '2026-12-08T09:00:00+00:00'


def platform(number, kind='handle', pattern=r'[\w.-]+'):
    return SimpleNamespace(
        id=f'site{number}', name=f'Site {number}', hosts=(f'site{number}.example',),
        handle_pattern=pattern, options={'identifier_kind': kind},
    )


def candidate(handle):
    return {
        'handle': handle,
        'source': 'public_web_search',
        'evidence_type': 'email_in_public_page',
        'evidence_url': 'https://source.example/contact',
    }


def response(url, body=''):
    return Response(url, 200, body, {'content-type': 'text/html'}, STAMP, 'ok')


class WaveSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_deep_mode_searches_all_compatible_registry_domains(self):
        queries=[]
        async def search(query):
            queries.append(query)
            return response('https://search.example/results'),[]
        providers=SimpleNamespace(async_search=AsyncMock(side_effect=search),
            net=SimpleNamespace(exhaustion_reason=Mock(return_value='')))
        with TemporaryDirectory() as directory:
            state=await expand_handles([candidate('published-alias')],providers,Path(directory)/'queue.json',
                                       registry=[platform(i) for i in range(15)],deep=True)
        self.assertEqual(len(queries),15)
        self.assertEqual(state['email_wave2_queue'][0]['status'],'searched')

    async def test_breadth_first_queries_share_budget_and_do_not_reuse_profile_slugs(self):
        queries=[]
        async def search(query):
            queries.append(query)
            return response('https://search.example/results'),[]
        providers=SimpleNamespace(async_search=AsyncMock(side_effect=search),
            net=SimpleNamespace(exhaustion_reason=Mock(return_value='')))
        candidates=[dict(candidate('seed'),provided_seed=True),candidate('new-alias'),
                    dict(candidate('platform-slug-123'),identifier_kind='profile_slug')]
        with TemporaryDirectory() as directory:
            state=await expand_handles(candidates,providers,Path(directory)/'queue.json',registry=[platform(1),platform(2)])
        self.assertEqual([query.split('"')[1] for query in queries],['new-alias','seed','new-alias','seed'])
        slug=next(entry for entry in state['email_wave2_queue'] if entry['handle']=='platform-slug-123')
        self.assertEqual(slug['status'],'skipped_with_reason')
        self.assertEqual(slug['queries_run'],[])

    async def test_cancellation_retains_completed_rows_and_labels_every_unrun_query(self):
        calls = 0

        async def search(query):
            nonlocal calls
            calls += 1
            if calls > 1:
                raise asyncio.CancelledError()
            return response('https://search.example/results'), [{'url': 'https://site1.example/contact'}]

        net = SimpleNamespace(
            async_get=AsyncMock(return_value=response('https://site1.example/contact', '<p>first_alias @next_alias</p>')),
            exhaustion_reason=Mock(return_value=''),
        )
        providers = SimpleNamespace(async_search=AsyncMock(side_effect=search), net=net)
        live = {'email_wave2_queue': [], 'email_wave3_queue': [], 'evidence': []}
        with TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'queue.json'
            with self.assertRaises(asyncio.CancelledError):
                await expand_handles([candidate('first_alias'), candidate('remaining_alias')], providers,
                                     checkpoint, registry=[platform(1), platform(2)], expansion_state=live)
            saved = json.loads(checkpoint.read_text(encoding='utf-8'))
        self.assertEqual(saved, live)
        self.assertTrue(any(row['type'] == 'public_page' and row['quote'] == 'first_alias @next_alias' for row in live['evidence']))
        self.assertEqual([entry['handle'] for entry in live['email_wave3_queue']], ['next_alias'])
        self.assertTrue(all(entry['status'] == 'budget_exhausted' for wave in (2, 3) for entry in live[f'email_wave{wave}_queue']))
        remaining = [row for row in live['evidence'] if row['state'] == 'budget_exhausted']
        self.assertEqual(len(remaining), 5)
        self.assertTrue(all(row['reason'] for row in remaining))

    async def test_three_handles_persist_before_search_and_expand_to_wave_three(self):
        originals = ['alpha.one', 'beta-two', 'naïve_name']
        registry = [platform(number) for number in range(3)]
        published = set()
        queries = []
        first_queue = None
        with TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'run.json'

            async def search(query):
                nonlocal first_queue
                if first_queue is None:
                    first_queue = json.loads(checkpoint.read_text(encoding='utf-8'))
                queries.append(query)
                handle = query.split('"')[1]
                host = query.split('site:', 1)[1]
                url = f'https://{host}/published/{len(queries)}'
                published.add(url)
                next_handle = 'next_' + str(originals.index(handle)) if handle in originals else 'last_handle'
                pages[url] = response(url, f'<p>{handle}: Published account @{next_handle}</p>')
                return response('https://search.example/results'), [{'url': url}]

            async def fetch(url, **kwargs):
                self.assertIn(url, published)
                return pages[url]

            pages = {}
            net = SimpleNamespace(async_get=AsyncMock(side_effect=fetch), exhaustion_reason=Mock(return_value=''))
            providers = SimpleNamespace(async_search=AsyncMock(side_effect=search), net=net)
            state = await expand_handles([candidate(value) for value in originals], providers, checkpoint, registry=registry)
            saved = json.loads(checkpoint.read_text(encoding='utf-8'))

        self.assertEqual([item['handle'] for item in first_queue['email_wave2_queue']], originals)
        self.assertTrue(all(item['queries_run'] == [] for item in first_queue['email_wave2_queue']))
        self.assertTrue(all(len(item['queries_planned']) == 3 for item in first_queue['email_wave2_queue']))
        wave_two = [row for row in state['evidence'] if row.get('wave') == 2 and row.get('type') == 'public_page']
        self.assertEqual(len(wave_two), 9)
        for handle in originals:
            self.assertEqual(sum(row['parent_handle'] == handle for row in wave_two), 3)
        self.assertEqual({item['handle'] for item in state['email_wave3_queue']}, {'next_0', 'next_1', 'next_2'})
        self.assertTrue(any(row.get('wave') == 3 and row.get('type') == 'public_page' for row in state['evidence']))
        self.assertFalse(any('"last_handle"' in query for query in queries))
        self.assertEqual(saved, state)
        self.assertEqual(net.async_get.await_count, len(published))

    async def test_budget_exhaustion_preserves_every_unrun_handle(self):
        net = SimpleNamespace(async_get=AsyncMock(), exhaustion_reason=Mock(return_value='Request budget exhausted'))
        providers = SimpleNamespace(async_search=AsyncMock(), net=net)
        with TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'run.json'
            state = await expand_handles([candidate('one'), candidate('two'), candidate('three')], providers, checkpoint, registry=[platform(1)])
            saved = json.loads(checkpoint.read_text(encoding='utf-8'))
        self.assertEqual(len(saved['email_wave2_queue']), 3)
        for entry in saved['email_wave2_queue']:
            self.assertEqual(entry['status'], 'budget_exhausted')
            self.assertEqual(entry['queries_run'], [])
        self.assertEqual(saved, state)
        providers.async_search.assert_not_awaited()
        net.async_get.assert_not_awaited()

    async def test_selection_caps_at_ten_and_skips_numeric_identifier_kind(self):
        queries = []

        async def search(query):
            queries.append(query)
            return response('https://search.example/results'), []

        registry = [platform(99, kind='numeric_id')] + [platform(number) for number in range(11)]
        net = SimpleNamespace(async_get=AsyncMock(), exhaustion_reason=Mock(return_value=''))
        providers = SimpleNamespace(async_search=AsyncMock(side_effect=search), net=net)
        with TemporaryDirectory() as directory:
            state = await expand_handles([candidate('sample_handle')], providers, Path(directory) / 'run.json', registry=registry)
        self.assertEqual(len(queries), 10)
        self.assertFalse(any('site99.example' in query for query in queries))
        self.assertTrue(all(query.startswith('"sample_handle" site:') for query in queries))
        self.assertEqual(state['email_wave2_queue'][0]['queries_run'], queries)
        net.async_get.assert_not_awaited()

    async def test_handle_shape_omits_incompatible_platforms(self):
        queries = []

        async def search(query):
            queries.append(query)
            return response('https://search.example/results'), []

        registry = [platform(1, pattern=r'[A-Za-z0-9]+'), platform(2, pattern=r'[\w.-]+')]
        net = SimpleNamespace(async_get=AsyncMock(), exhaustion_reason=Mock(return_value=''))
        providers = SimpleNamespace(async_search=AsyncMock(side_effect=search), net=net)
        with TemporaryDirectory() as directory:
            await expand_handles([candidate('naïve.name-2')], providers, Path(directory) / 'run.json', registry=registry)
        self.assertEqual(queries, ['"naïve.name-2" site:site2.example'])
