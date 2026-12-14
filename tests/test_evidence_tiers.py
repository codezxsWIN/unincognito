import unittest
from unincognito.model import Candidate, Evidence, score


class EvidenceTierTests(unittest.TestCase):
    def evaluate(self,tier,expected):
        node=Candidate('https://github.com/synthetic',state='ok')
        node.evidence=[Evidence('https://example.org/source',node.url,'crosslink','https://example.org/source',
                                'Synthetic source quote','a'*64,1,strength_tier=tier)]
        score(node,{'https://example.org/source':1.0})
        row=node.calculation['families'][0]
        self.assertEqual(row['tier'],tier)
        self.assertEqual(row['weight'],expected)
        return node.score

    def test_self_declaration_plus_fetch(self):self.evaluate('self_declaration_plus_fetch_confirmation',5.0)
    def test_self_declaration_plus_handle(self):self.evaluate('self_declaration_plus_handle_match',3.5)
    def test_bio_link_plus_fetch(self):self.evaluate('bio_link_plus_fetch_confirmation',3.0)
    def test_platform_field(self):self.evaluate('platform_field',2.0)
    def test_search_result_plus_fetch(self):self.evaluate('search_result_plus_fetch_confirmation',1.5)
    def test_handle_alone(self):self.evaluate('handle_match_alone',0.6)
    def test_name_alone_is_lower_than_confirmed_declaration(self):
        self.assertLess(self.evaluate('name_match_alone',0.2),self.evaluate('self_declaration_plus_fetch_confirmation',5.0))

    def test_verified_crypto_retains_its_proof_weight_and_one_source_cap(self):
        node=Candidate('https://github.com/synthetic',state='ok')
        node.evidence=[Evidence('subject:test',node.url,'proof','https://example.org/proof',
                                'Locally verified signed binding','a'*64,1,hard=True)]
        score(node,{'subject:test':1.0})
        row=node.calculation['families'][0]
        self.assertEqual((row['tier'],row['weight']),('verified_cryptographic_proof',4.0))
        self.assertEqual(node.score,0.84)
        self.assertEqual(node.tier,'probable')

    def test_unverified_or_noncrypto_claim_cannot_select_verified_crypto_tier(self):
        for mechanism,hard in [('proof',False),('crosslink',False),('crosslink',True)]:
            with self.subTest(mechanism=mechanism,hard=hard):
                node=Candidate('https://github.com/synthetic',state='ok')
                node.evidence=[Evidence('subject:test',node.url,mechanism,'https://example.org/claim',
                                       'Published claim','a'*64,1,hard=hard,
                                       strength_tier='verified_cryptographic_proof')]
                score(node,{'subject:test':1.0})
                row=node.calculation['families'][0]
                self.assertEqual((row['tier'],row['weight']),('platform_field',2.0))

if __name__=='__main__':unittest.main()
