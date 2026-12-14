import json
import unittest
from unincognito.anonymize import Anonymizer


class AnonymizerPunctuationTests(unittest.TestCase):
    def test_sentence_punctuation_redacts_handles_in_every_nested_evidence_copy(self):
        row={'quote':'Find @branch_one.','source_hash':'a'*64}
        value={'graph':{'nodes':[{'handle':'branch_one','evidence':[row]}],'edges':[row],'evidence':[row]},
               'email_discovery_evidence':[row],'discovered_identities':[{'handle':'branch_one','evidence_quote':row['quote']}]}
        output=Anonymizer().result(value)
        self.assertNotIn('branch_one',json.dumps(output));self.assertIn('@[handle-1].',json.dumps(output))
        self.assertTrue(output['email_discovery_evidence'][0]['quote_redacted']);self.assertEqual(output['graph']['edges'][0]['source_hash'],'a'*64)
        self.assertEqual(value['graph']['edges'][0]['quote'],'Find @branch_one.')

    def test_dotted_extensions_and_source_hosts_are_preserved(self):
        anon=Anonymizer();anon.learn({'handle':'branch-one'})
        self.assertEqual(anon.redact('branch-one.extra'), 'branch-one.extra')
        self.assertEqual(anon.redact('https://branch-one.example.org/branch-one'), 'https://branch-one.example.org/[handle-1]')
        self.assertEqual(anon.redact('(@branch-one...)'), '(@[handle-1]...)')
        self.assertEqual(anon.redact('a-branch-one'), 'a-branch-one')

    def test_unicode_combining_marks_and_dotted_aliases_receive_stable_labels(self):
        anon=Anonymizer();value={'handles':[{'handle':'लेखक'},{'handle':'writer.code'}],'quote':'@लेखक. Find writer.code.'}
        output=anon.result(value)
        self.assertNotIn('लेखक',json.dumps(output,ensure_ascii=False));self.assertNotIn('writer.code',json.dumps(output))
        self.assertEqual(output['quote'],'@[handle-1]. Find [handle-2].')

    def test_casefold_expansions_redact_original_spelling_and_ascii_variant(self):
        output=Anonymizer().result({'handle':'Straße','quote':'Find @Straße. Also STRASSE.'})
        self.assertEqual(output['quote'],'Find @[handle-1]. Also [handle-1].')


if __name__=='__main__':unittest.main()
