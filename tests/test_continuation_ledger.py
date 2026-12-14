"""Saved-run state contracts; local receipts, no external requests."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store


class ContinuationLedgerTests(unittest.TestCase):
    def prepare(self, directory):
        root = Path(directory)
        store = Store(root / 'db')
        store.confirm('subject', 'Example Person', {'occupation': 'Student'}, True, True)
        engine = Engine(store, 'subject', root / 'cache', 'offline', budget=37,
                        scan_profile='deep', max_nodes=71, max_hops=2)
        quotation = 'Synthetic state-contract observation'
        response = Response('https://github.com/seed-alias', 200,
                            quotation, {}, '2026-01-01', 'ok')
        seed = engine.add(response.url, engine.root, 'seed', response, quotation, 0)
        seed.provided_seed = True
        engine.pages[seed.url] = Page(seed.url, response)
        alias = engine.add('https://github.com/other-alias', seed.url, 'seed',
                           response, quotation, 1)
        alias.operator_decision = 'needs_review'
        engine.wave2_queue_ordered = [dict(handle=alias.handle, distance=0.7,
                                         tier='front', source='profile')]
        engine.wave3_reason = 'Pending profile requires operator review'
        engine.wave_probe_queue = [dict(handle=alias.handle, parent=alias.url, wave=2)]
        engine.platform_probes = [dict(handle=alias.handle, parent=alias.url,
                                      platform='codeberg', state='rate_limited',
                                      http_status=429, profile_url='https://codeberg.org/other-alias',
                                      fetched_at='2026-01-01', requested=True, note='Retry later')]
        engine.deferred_leads = [dict(url='https://example.org/unfetched', reason='Node budget exhausted')]
        engine.expansion_queue = [dict(url=alias.url, state='awaiting-review')]
        saved = engine.result(final=True)
        saved.update(run_id='source-run', state='awaiting-review')
        return root, store, saved, alias.url

    def test_review_preserves_queues_coverage_and_all_original_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, alias = self.prepare(directory)
            original = deepcopy(saved)
            continued = Engine(store, 'subject', root / 'next', 'offline',
                               review_from=saved, approved_urls=[alias])
            result = continued.result()
            self.assertEqual(result['wave2_queue_ordered'], saved['wave2_queue_ordered'])
            self.assertEqual(result['wave3_reason'], saved['wave3_reason'])
            self.assertEqual(result['wave_probe_queue'], saved['wave_probe_queue'])
            self.assertEqual(result['deferred_leads'], saved['deferred_leads'])
            self.assertEqual(result['expansion_queue'], saved['expansion_queue'])
            self.assertEqual(result['limits'], saved['limits'])
            rows = result['coverage_matrix']
            self.assertEqual(len(rows), len(saved['coverage_matrix']))
            self.assertTrue(all(row['carried_from_run'] == 'source-run' for row in rows))
            self.assertEqual([{k: v for k, v in row.items() if k != 'carried_from_run'} for row in rows],
                             saved['coverage_matrix'])
            self.assertEqual(continued.net.used, 0)
            self.assertEqual(saved, original)

    def test_new_probe_updates_carried_cell_without_dropping_other_cells(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, alias = self.prepare(directory)
            saved.pop('wave_probe_queue', None)
            continued = Engine(store, 'subject', root / 'next', 'offline',
                               review_from=saved, approved_urls=[alias])
            continued.platform_probes.append(dict(handle='other-alias', parent=alias,
                platform='codeberg', state='absent', http_status=404,
                profile_url='https://codeberg.org/other-alias', fetched_at='2026-01-02', note='Not found'))
            result = continued.result()
            rows = result['coverage_matrix']
            self.assertEqual(len(rows), len(saved['coverage_matrix']))
            self.assertEqual(len({(r['handle'], r['platform']) for r in rows}), len(rows))
            changed = next(r for r in rows if r['platform'] == 'codeberg')
            self.assertEqual((changed['result'], changed['http_status']), ('absent', 404))
            self.assertNotIn('carried_from_run', changed)
            self.assertTrue(all(r.get('carried_from_run') == 'source-run'
                                for r in rows if r['platform'] != 'codeberg'))

    def test_legacy_saved_coverage_survives_without_internal_probe_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, alias = self.prepare(directory)
            saved.pop('wave_probe_queue', None)
            continued = Engine(store, 'subject', root / 'next', 'offline',
                               review_from=saved, approved_urls=[])
            self.assertEqual(len(continued.result()['coverage_matrix']), len(saved['coverage_matrix']))

    def test_deep_dive_carries_coverage_but_keeps_its_explicit_fresh_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, alias = self.prepare(directory)
            saved['wave_stop_reason'] = 'Request budget exhausted'
            continued = Engine(store, 'subject', root / 'next', 'offline', budget=9,
                               expansion_from=saved, expansion_seed=alias, expansion_confirmed=True)
            result = continued.result()
            self.assertEqual(len(result['coverage_matrix']), len(saved['coverage_matrix']))
            self.assertEqual(result['limits']['requests'], 9)
            self.assertEqual(result['wave_stop_reason'], '')
            self.assertEqual(continued.net.used, 0)

    def test_distinct_handles_from_one_parent_never_share_probe_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, alias = self.prepare(directory)
            engine = Engine(store, 'subject', root / 'next', 'offline')
            engine.wave_probe_queue = [dict(handle=h, parent=alias, wave=2)
                                       for h in ('plain-alias', 'alias.bsky.social')]
            engine.platform_probes = [dict(handle=h, parent=alias, platform='codeberg',
                                           state=state, http_status=status, note=state)
                                      for h, state, status in (
                                          ('plain-alias', 'absent', 404),
                                          ('alias.bsky.social', 'rate_limited', 429))]
            rows = [r for r in engine.coverage_matrix() if r['platform'] == 'codeberg']
            self.assertEqual([(r['handle'], r['result'], r['http_status']) for r in rows],
                             [('plain-alias', 'absent', 404), ('alias.bsky.social', 'rate_limited', 429)])

    def test_fetched_parent_does_not_confirm_a_different_handle(self):
        with tempfile.TemporaryDirectory() as directory:
            root, store, saved, alias = self.prepare(directory)
            engine = Engine(store, 'subject', root / 'next', 'offline')
            response = Response(alias, 200, 'Synthetic parent profile', {}, '2026-01-01', 'ok')
            node = engine.add(alias, engine.root, 'seed', response, 'Synthetic parent profile', 0)
            engine.pages[alias] = Page(alias, response)
            engine.wave_probe_queue = [dict(handle='different-alias', parent=node.url, wave=2)]
            row = next(r for r in engine.coverage_matrix() if r['platform'] == 'github')
            self.assertEqual((row['result'], row['http_status']), ('pending', 0))


if __name__ == '__main__':
    unittest.main()
