"""Review wave scheduling through real parsers and temporary offline receipts."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.net import Response, Transport
from unincognito.platform_registry import platforms
from unincognito.store import Store


class ReviewWaveTests(unittest.TestCase):
    def setup_review(self, directory):
        root = Path(directory)
        store = Store(root / 'data')
        store.confirm('subject', 'Example Person', {'occupation': 'Student'}, True, True)
        cache = root / 'receipts'
        transport = Transport(cache, 'offline')
        for handle, target in [('first-alias', 'second-alias'), ('second-alias', 'third-alias'),
                               ('third-alias', '')]:
            body = dict(login=handle, type='User', name='Example Person', bio='Student',
                        blog='https://github.com/' + target if target else '', location=None, company=None)
            transport.put(Response('https://api.github.com/users/' + handle, 200, json.dumps(body),
                                   {'content-type': 'application/json'}, '2026-01-01', 'ok', 'SYNTHETIC scheduler case'))
            transport.put(Response('https://api.github.com/users/' + handle + '/social_accounts', 200, '[]',
                                   {'content-type': 'application/json'}, '2026-01-01', 'ok'))
            transport.put(Response('https://api.github.com/repos/' + handle + '/' + handle + '/readme',
                                   404, '{}', {}, '2026-01-01', 'absent'))
            transport.put(Response('https://dev.to/api/users/by_username?url=' + handle,
                                   404, '{}', {}, '2026-01-01', 'absent'))
        initial = Engine(store, 'subject', cache, 'offline', budget=23,
                         disabled=('email', 'proof', 'domain'))
        receipt = Response('https://search.example.org', 200, 'SYNTHETIC indexed lead', {}, '2026-01-01', 'ok')
        node = initial.add('https://github.com/first-alias', initial.root, 'seed', receipt,
                           'Example Person - Student', 0)
        node.operator_decision = 'needs_review'
        initial.handles.add(node.handle)  # The old wave deferred this handle for review.
        initial.wave2_queue_ordered = [dict(handle=node.handle, distance=1.0, tier='front', source='search_result')]
        initial.wave_probe_queue = [dict(handle=node.handle, parent=node.url, wave=2)]
        saved = initial.result(final=True)
        saved.update(run_id='original-review', requests=2, elapsed_seconds=1)
        return root, store, saved, node.url

    def test_approved_profile_resumes_remaining_waves_without_starting_wave_four(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, selected = self.setup_review(directory)
            registry = [p for p in platforms() if p.id in ('github', 'devto')]
            with patch('unincognito.platform_registry.platforms', return_value=registry):
                resumed = Engine(store, 'subject', root / 'receipts', 'offline',
                                 review_from=saved, approved_urls=[selected],
                                 disabled=('email', 'proof', 'domain'))
                result = resumed.run()
            self.assertEqual(result['limits'], saved['limits'])
            self.assertEqual(result['requests'], 2)
            self.assertEqual(resumed.net.used, 0)
            probed = {p['handle'] for p in result['platform_probes'] if p.get('http_status') == 404}
            self.assertIn('first-alias', probed)
            self.assertIn('second-alias', probed)
            self.assertNotIn('third-alias', probed)
            self.assertIn('second-alias', {q['handle'] for q in result['wave3_queue_ordered']})
            second = next(n for n in result['graph']['nodes'] if n['handle'] == 'second-alias')
            self.assertEqual(second['namesake_status'], 'self_declared_link')
            self.assertLess(second['score'], 0.28)  # Permission to inspect is not an identity-score increase.
            self.assertTrue(any(row.get('handle') == 'third-alias' and 'wave' in row['reason'].lower()
                                for row in result['deferred_leads']))
            observed = [e['url'] for e in result['events']]
            self.assertIn('https://api.github.com/users/second-alias', observed)
            self.assertIn('https://api.github.com/users/third-alias', observed)
            self.assertFalse(any('Offline receipt missing' in e.get('note', '') and
                                 '/users/by_username' in e['url'] for e in result['events']))

    def test_saved_completed_probe_is_not_fetched_again(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, selected = self.setup_review(directory)
            saved['platform_probes'] = [dict(handle='first-alias', parent=selected, platform='devto',
                profile_url='https://dev.to/first-alias', state='absent', http_status=404,
                requested=True, note='Previously fetched definitive absence')]
            registry = [p for p in platforms() if p.id in ('github', 'devto')]
            with patch('unincognito.platform_registry.platforms', return_value=registry):
                resumed = Engine(store, 'subject', root / 'receipts', 'offline',
                                 review_from=saved, approved_urls=[selected],
                                 disabled=('email', 'proof', 'domain'))
                result = resumed.run()
            self.assertFalse(any(e['url'] == 'https://dev.to/api/users/by_username?url=first-alias'
                                 for e in result['events'] if not e.get('carried_from_run')))
            self.assertEqual(len([p for p in result['platform_probes'] if p.get('handle') == 'first-alias'
                                  and p['platform'] == 'devto']), 1)
            self.assertEqual(result['requests'], 2)

    def test_lower_saved_wave_cap_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, selected = self.setup_review(directory)
            saved['limits']['waves'] = 2
            registry = [p for p in platforms() if p.id in ('github', 'devto')]
            with patch('unincognito.platform_registry.platforms', return_value=registry):
                resumed = Engine(store, 'subject', root / 'receipts', 'offline',
                                 review_from=saved, approved_urls=[selected],
                                 disabled=('email', 'proof', 'domain'))
                result = resumed.run()
            self.assertEqual(result['limits']['waves'], 2)
            self.assertFalse(any(p.get('handle') == 'second-alias' for p in result['platform_probes']))
            self.assertTrue(any(d.get('handle') == 'second-alias' and d['next_wave'] == 3
                                for d in result['deferred_leads']))

    def test_rejecting_review_does_not_reopen_saved_evidence_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, selected = self.setup_review(directory)
            saved['evidence_pages'] = [dict(url='https://example.org/post', title='Unfetched post',
                                           kind='post', parent=selected, quote='Potential context')]
            resumed = Engine(store, 'subject', root / 'receipts', 'offline',
                             review_from=saved, approved_urls=[], disabled=('email', 'proof', 'domain'))
            result = resumed.run()
            self.assertEqual(resumed.net.events, saved['events'])
            self.assertEqual(result['requests'], 2)


if __name__ == '__main__':
    unittest.main()
