"""Typed evidence graphs built from public channel and search observations."""
from dataclasses import asdict
import unittest

from unincognito.model import Candidate, Evidence, graph_dict


STAMP = '2026-12-08T09:00:00+00:00'
SEED = {'url': 'email-sha256:' + 'a' * 64, 'kind': 'email_seed',
        'identifier': 'subject@example.org', 'email_sha256': 'a' * 64}


def observations():
    return [
        {'type': 'hibp_breach', 'method': 'hibp', 'site': 'example.com',
         'source_url': 'https://haveibeenpwned.com/PwnedWebsites#Example',
         'quote': 'Breach Example (2020-01-01) exposed Email addresses',
         'breach_date': '2020-01-01', 'confidence': 'medium', 'fetched_at': STAMP},
        {'type': 'gravatar_profile', 'method': 'gravatar',
         'source_url': 'https://en.gravatar.com/' + 'a' * 64,
         'profile_urls': ['https://github.com/sample', 'https://personal.example/about'],
         'candidates': [{'handle': 'sample', 'profile_url': 'https://github.com/sample'}],
         'quote': 'Published writing and code', 'confidence': 'medium', 'fetched_at': STAMP},
        {'type': 'email_in_public_page', 'method': 'public_web_search',
         'page_url': 'https://example.org/contact', 'source_url': 'https://example.org/contact',
         'page_hash': 'b' * 64, 'quote': 'subject@example.org @sample',
         'extracted_handles': ['sample'], 'platform_links': ['https://github.com/sample'],
         'archived': False, 'fetched_at': STAMP, 'confidence': 'medium'},
        {'type': 'email_search_results', 'method': 'public_web_search',
         'source_url': 'https://search.example/results', 'page_hash': 'c' * 64,
         'query': '"sample" site:github.com', 'returned_urls': ['https://github.com/sample'],
         'parent_handle': 'sample', 'wave': 2, 'fetched_at': STAMP},
        {'type': 'public_page', 'method': 'public_web_search',
         'page_url': 'https://github.com/sample', 'source_url': 'https://github.com/sample',
         'page_hash': 'd' * 64, 'quote': 'Find @another_writer',
         'extracted_handles': ['another_writer'], 'platform_links': [],
         'parent_handle': 'sample', 'wave': 2, 'fetched_at': STAMP, 'confidence': 'medium'},
        {'type': 'public_page', 'method': 'public_web_search',
         'page_url': 'https://example.org/history',
         'source_url': 'https://web.archive.org/web/20240102030405/https://example.org/history',
         'page_hash': 'e' * 64, 'quote': 'Public historical writing',
         'extracted_handles': [], 'platform_links': [], 'parent_handle': 'another_writer',
         'wave': 3, 'archived': True, 'archive_date': '2024-01-02T03:04:05+00:00',
         'fetched_at': STAMP, 'confidence': 'medium'},
    ]


class PublicEvidenceGraphTests(unittest.TestCase):
    def test_channel_and_wave_rows_form_typed_graph_with_resolvable_evidence(self):
        rows = observations()
        graph = graph_dict({}, public_seed=SEED, public_evidence=rows)
        nodes = {node['url']: node for node in graph['nodes']}
        records = {row['id']: row for row in graph['evidence']}
        self.assertEqual(graph['seed_url'], SEED['url'])
        self.assertEqual(nodes[SEED['url']]['hop'], 0)
        self.assertTrue(nodes[SEED['url']]['provided_seed'])
        self.assertEqual({node['kind'] for node in nodes.values()}, {
            'email_seed', 'breach_record', 'public_profile', 'personal_site',
            'public_page', 'handle_lead', 'archived_page'})
        self.assertEqual(len(records), len(rows))
        for edge in graph['edges']:
            self.assertIn(edge['parent'], nodes)
            self.assertIn(edge['target'], nodes)
            self.assertIn(edge['evidence_id'], records)
            self.assertTrue(edge['reason'])
            self.assertTrue(edge['source_url'])
            self.assertTrue(edge['quote'])
            self.assertEqual(edge['source_hash'], records[edge['evidence_id']]['source_hash'])
        self.assertTrue(all(node['score'] is None for node in nodes.values()))
        self.assertEqual(nodes['https://example.org/history']['hop'], 4)
        breach = next(row for row in records.values() if row['type'] == 'hibp_breach')
        self.assertEqual(breach['hash_basis'], 'evidence_record')
        public = next(row for row in records.values() if row['type'] == 'email_in_public_page')
        self.assertEqual(public['hash_basis'], 'response_body')
        self.assertNotIn('id', rows[0])

    def test_repeated_rows_do_not_duplicate_edges_or_inflate_depth(self):
        rows = observations()
        once = graph_dict({}, public_seed=SEED, public_evidence=rows)
        twice = graph_dict({}, public_seed=SEED, public_evidence=rows + rows)
        self.assertEqual(once, twice)

    def test_declaration_and_review_keep_their_evidence_types(self):
        rows = [
            {'type': 'self_declaration', 'target_url': 'https://github.com/sample',
             'source_url': 'https://example.org/about', 'quote': 'My code account is sample',
             'fetched_at': STAMP},
            {'type': 'operator_reviewed', 'target_url': 'https://github.com/sample',
             'source_url': 'operator:review', 'quote': 'Operator accepted this lead', 'at': STAMP},
        ]
        graph = graph_dict({}, public_seed=SEED, public_evidence=rows)
        self.assertEqual({edge['type'] for edge in graph['edges']},
                         {'profile_declares_account', 'operator_reviewed'})
        self.assertEqual(len(graph['evidence']), 2)

    def test_legacy_graph_remains_unchanged_and_can_join_public_graph(self):
        candidate = Candidate('https://github.com/sample')
        item = Evidence(SEED['url'], candidate.url, 'email', 'https://example.org/contact',
                        'Published email', 'f' * 64, 1)
        candidate.evidence.append(item)
        candidates = {candidate.url: candidate}
        expected = {'nodes': [asdict(candidate)], 'edges': [
            {'id': item.id, **asdict(item), 'confidence': candidate.score,
             'explanation': candidate.explanation}]}
        self.assertEqual(graph_dict(candidates), expected)
        combined = graph_dict(candidates, public_seed=SEED, public_evidence=[])
        records = {row['id']: row for row in combined['evidence']}
        self.assertTrue(all(edge['evidence_id'] in records for edge in combined['edges']))

    def test_two_supplied_seeds_each_start_at_zero_and_keep_real_document_chain_depth(self):
        first='https://github.com/first-seed';second='https://github.com/second-seed'
        document='https://github.com/second-seed/project/blob/main/README.md'
        target='https://x.com/declared-alias'
        rows=[dict(type='public_page',page_url=second,source_url='https://api.github.com/users/second-seed',
                   provided_seed=True,quote='Supplied second account',fetched_at=STAMP),
              dict(type='public_page',page_url=document,parent_url=second,source_url=document,
                   content_kind='repository_readme',quote='My Twitter',fetched_at=STAMP),
              dict(type='profile_published_link',target_url=target,parent_url=document,source_url=document,
                   quote='My Twitter: '+target,fetched_at=STAMP)]
        graph=graph_dict({},public_seed=dict(url=first,kind='public_profile'),public_evidence=rows)
        depths={node['url']:node['hop'] for node in graph['nodes']}
        self.assertEqual((depths[first],depths[second],depths[document],depths[target]),(0,0,1,2))

