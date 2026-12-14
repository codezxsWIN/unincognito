"""Phase 1: whole-sentence public self-declaration extraction."""
import unittest

from unincognito.self_declaration import extract_self_declarations


SOURCE='https://example.org/about'
HASH='a'*64
FETCHED='2026-01-01T00:00:00Z'


class SelfDeclarationTests(unittest.TestCase):
    def check_sentence(self,sentence,platforms):
        rows=extract_self_declarations(sentence,SOURCE,HASH,FETCHED)
        self.assertEqual(len(rows),len(platforms))
        self.assertEqual({row['declared_platform'] for row in rows},set(platforms))
        for row in rows:
            self.assertEqual(row['type'],'self_declaration')
            self.assertEqual(row['quote'],sentence)
            self.assertEqual((row['source_url'],row['source_hash'],row['fetched_at']),
                             (SOURCE,HASH,FETCHED))
            self.assertIn('declared_handle',row)
        return rows

    def test_one_platform_with_profile_url(self):
        rows=self.check_sentence('Find me on GitHub at https://github.com/synthetic-user.',{'github'})
        self.assertEqual(rows[0]['declared_handle'],'synthetic-user')

    def test_two_platforms(self):
        self.check_sentence('I am on GitHub and GitLab.',{'github','gitlab'})

    def test_three_platforms_share_whole_sentence(self):
        self.check_sentence('You can find me on GitHub, GitLab and Reddit.',{'github','gitlab','reddit'})

    def test_four_platforms_case_insensitive(self):
        self.check_sentence("I'm active on GITHUB, gitlab, Reddit and Medium.",{'github','gitlab','reddit','medium'})

    def test_self_reference_without_platform_is_not_evidence(self):
        self.check_sentence('I write at home when the rain falls.',set())

    def test_handle_without_platform_is_ambiguous(self):
        self.check_sentence('You can find me as @synthetic-user.',set())

    def test_wrapped_sentence_is_not_split(self):
        sentence='Find me on GitHub,\nGitLab and Reddit.'
        self.check_sentence(sentence,{'github','gitlab','reddit'})

    def test_negated_platform_is_not_a_self_claim(self):
        self.check_sentence('I am not on GitHub.',set())

    def test_one_handle_is_not_assigned_to_multiple_platforms(self):
        rows=self.check_sentence('Find me on GitHub @alice and Reddit.',{'github','reddit'})
        self.assertTrue(all(row['declared_handle'] is None for row in rows))


if __name__=='__main__': unittest.main()
