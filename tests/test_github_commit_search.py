"""GitHub commit-window parsing tests; live evidence is recorded separately."""
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from unincognito.net import Response, Transport, run_sync
from unincognito.providers import Providers


STAMP = '2026-01-01T00:00:00Z'


def url(page, role='author'):
    return 'https://api.github.com/search/commits?' + urlencode(
        {'q': role + ':example', 'per_page': 100, 'page': page})


def item(email, login='example', role='author'):
    return {role: {'login': login}, 'commit': {role: {'name': 'Example', 'email': email}}}


def receipt(net, page, data, status=200, state='ok', role='author'):
    response = Response(url(page, role), status, json.dumps(data), {'content-type': 'application/json'}, STAMP, state)
    net.put(response)
    return response


class GithubCommitSearchTests(unittest.TestCase):
    def transport(self, directory):
        net = Transport(Path(directory), mode='offline', budget=20)
        receipt(net, 1, {'items': [], 'total_count': 0, 'incomplete_results': False}, role='committer')
        return net

    def test_finds_addresses_beyond_first_five_and_preserves_page_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            first = [item('same@example.org') for _ in range(95)]
            first += [item('later@example.org'), item('same@example.org', login='someoneelse'),
                      {'author': 'bad'}, item('42+example@users.noreply.github.com'), item(123)]
            receipt(net, 1, {'total_count': 102, 'incomplete_results': False, 'items': first})
            receipt(net, 2, {'total_count': 102, 'incomplete_results': False,
                             'items': [item('second@example.org'), item('LATER@example.org')]})
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found], ['same@example.org', 'later@example.org', 'second@example.org'])
            self.assertEqual([entry[1].url for entry in found], [url(1), url(1), url(2)])
            self.assertEqual([event['url'] for event in net.events], [url(1), url(1, 'committer'), url(2)])
            self.assertIn('second@example.org', found[-1][2])

    def test_failed_later_page_retains_prior_evidence_without_absence_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            receipt(net, 1, {'total_count': 150, 'items': [item('first@example.org') for _ in range(100)]})
            receipt(net, 2, {'message': 'limited'}, status=429, state='rate_limited')
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found], ['first@example.org'])
            self.assertEqual(net.events[-1]['state'], 'rate_limited')

    def test_malformed_items_do_not_crash_and_short_window_is_marked_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            receipt(net, 1, {'total_count': 20, 'items': [None, {'author': []},
                    {'author': {'login': 'example'}, 'commit': {'author': []}}, item('valid@example.org')]})
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found], ['valid@example.org'])
            self.assertIn('not a complete history', next(event for event in net.events if event['url']==url(1))['note'])

    def test_result_cap_is_reported_and_does_not_query_page_six(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            for page in range(1, 6):
                receipt(net, page, {'total_count': 700, 'items': [item('same@example.org') for _ in range(100)]})
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual(len(found), 1)
            self.assertEqual(len(net.events), 6)
            self.assertIn('500-result scan limit', net.events[-1]['note'])

    def test_committer_metadata_is_bound_to_the_committer_account(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            receipt(net, 1, {'items': [], 'total_count': 0})
            entries = [item('committer@example.org', role='committer'),
                       item('other@example.org', login='someoneelse', role='committer'),
                       item('author-only@example.org'),
                       item('42+example@users.noreply.github.com', role='committer')]
            response = receipt(net, 1, {'items': entries, 'total_count': len(entries)}, role='committer')
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found], ['committer@example.org'])
            self.assertEqual((found[0][1].url, found[0][1].body_hash), (response.url, response.body_hash))
            self.assertEqual(json.loads(found[0][2]), entries[0]['commit']['committer'])

    def test_roles_are_interleaved_before_a_second_author_page(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            receipt(net, 1, {'items': [item('same@example.org')] * 100, 'total_count': 101})
            receipt(net, 2, {'items': [item('last@example.org')], 'total_count': 101})
            receipt(net, 1, {'items': [item('committer@example.org', role='committer')],
                             'total_count': 1}, role='committer')
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found],
                             ['same@example.org', 'committer@example.org', 'last@example.org'])
            self.assertEqual([event['url'] for event in net.events],
                             [url(1), url(1, 'committer'), url(2)])

    def test_duplicate_address_across_roles_is_queried_once_downstream(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            receipt(net, 1, {'items': [item('same@example.org')], 'total_count': 1})
            receipt(net, 1, {'items': [item('SAME@example.org', role='committer')],
                             'total_count': 1}, role='committer')
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found], ['same@example.org'])

    def test_blocked_committer_keeps_author_evidence_and_the_blocked_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            receipt(net, 1, {'items': [item('author@example.org')], 'total_count': 1})
            receipt(net, 1, {'message': 'forbidden'}, status=403, state='blocked', role='committer')
            found = run_sync(Providers(net).async_commits('example'))
            self.assertEqual([entry[0] for entry in found], ['author@example.org'])
            self.assertEqual(net.events[-1]['state'], 'blocked')

    def test_exhausted_shared_budget_does_not_schedule_either_role(self):
        with tempfile.TemporaryDirectory() as directory:
            net = self.transport(directory)
            net.used = net.budget
            self.assertEqual(run_sync(Providers(net).async_commits('example')), [])
            self.assertEqual(net.events, [])


if __name__ == '__main__':
    unittest.main()
