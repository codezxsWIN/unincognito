"""Hand-calculated software contracts, not cohort results or network-adapter mocks."""
from copy import deepcopy
import unittest
from unincognito.evaluation import metrics


class EvaluationMetricsTests(unittest.TestCase):
    def run_data(self,nodes=(),**changes):
        run=dict(subject_id='test',subject_name='Example Adult',state='complete',
                 graph={'nodes':list(nodes)},events=[],notes=[],proof_failures=[])
        run.update(changes);return run

    def account(self,handle,tier='probable',**changes):
        return dict(url='https://github.com/'+handle,state='ok',tier=tier,**changes)

    def truth(self,accounts=(),**changes):
        return {'subjects':{'test':dict(accounts=list(accounts),**changes)}}

    def test_seed_and_linked_ids_never_count_as_predictions(self):
        seed=self.account('anchor','high',provided_seed=True)
        found=self.account('quietforest')
        wrong=self.account('wrongperson','high')
        identifier=dict(url='https://discord.com/users/123456789012345678',state='ok',tier='high',kind='linked_identifier')
        result=metrics([self.run_data([seed,found,wrong,identifier])],self.truth([seed['url'],found['url']]))
        self.assertEqual((result['high_total'],result['high_correct'],result['wrong_high']),(1,0,1))
        self.assertEqual((result['recovered'],result['true_accounts'],result['recall']),(1,1,1.0))
        self.assertEqual((result['candidate_correct'],result['candidate_total'],result['candidate_precision']),(1,2,0.5))
        self.assertEqual(result['cases'][0]['wrong_high'],[wrong['url']])
        self.assertEqual(result['cases'][0]['linked_identifiers'],[identifier['url']])

    def test_seed_only_and_metadata_only_have_no_discovery_denominators(self):
        seed=self.account('anchor','high',provided_seed=True)
        identifier=dict(url='https://discord.com/users/123456789012345678',state='ok',tier='high',kind='linked_identifier')
        result=metrics([self.run_data([seed,identifier],state='insufficient-evidence')],self.truth([seed['url']],expected_decline=True))
        for key in ('high_precision','recall','candidate_precision','non_obvious_recall'):self.assertIsNone(result[key])
        self.assertEqual(result['wrong_high'],0);self.assertEqual(result['correct_declines'],1)

    def test_non_obvious_recovery_has_an_independent_denominator(self):
        alias=self.account('quietforest','high');obvious=self.account('example-adult','possible')
        result=metrics([self.run_data([alias,obvious])],self.truth([alias['url'],obvious['url']]))
        self.assertEqual(result['recall'],0.5)
        self.assertEqual((result['non_obvious_recovered'],result['non_obvious_total'],result['non_obvious_recall']),(1,1,1.0))
        self.assertEqual(result['high_precision'],1.0)

    def test_canonical_account_urls_are_compared_once(self):
        first=self.account('QuietForest','high');second=dict(first,url='https://www.github.com/quietforest/')
        result=metrics([self.run_data([first,second])],self.truth(['https://github.com/quietforest']))
        self.assertEqual((result['high_total'],result['high_correct'],result['candidate_total']),(1,1,1))

    def test_seed_alias_cannot_reenter_predictions_as_a_discovered_url(self):
        seed=self.account('Anchor','high',provided_seed=True)
        alias=self.account('anchor','high');alias['url']='https://www.github.com/anchor/'
        result=metrics([self.run_data([seed,alias])],self.truth([seed['url']]))
        self.assertEqual((result['high_total'],result['candidate_total'],result['true_accounts']),(0,0,0))
        self.assertEqual(result['wrong_high'],0)

    def test_unfinished_work_prevents_a_false_correct_decline(self):
        variants=[{'platform_searches':{'x':{'state':'search_limit'}}},
                  {'coverage_matrix':[{'result':'budget_exhausted'}]},
                  {'document_queue':[{'state':'deadline_exhausted'}]},
                  {'expansion_queue':[{'state':'unattempted'}]}]
        for work in variants:
            with self.subTest(work=work):
                result=metrics([self.run_data(state='insufficient-evidence',**work)],self.truth(expected_decline=True))
                self.assertEqual((result['correct_declines'],result['inconclusive_declines']),(0,1))
                self.assertTrue(result['cases'][0]['unfinished_states'])

    def test_budget_description_alone_does_not_mean_exhaustion(self):
        result=metrics([self.run_data(state='insufficient-evidence',notes=['Completed within the 100-request budget'])],self.truth(expected_decline=True))
        self.assertEqual((result['correct_declines'],result['inconclusive_declines']),(1,0))

    def test_missing_receipt_remains_a_failure_and_inconclusive_decline(self):
        events=[dict(state='unknown',note='Offline receipt missing; no network attempted')]
        result=metrics([self.run_data(state='insufficient-evidence',events=events)],self.truth(expected_decline=True))
        self.assertEqual((result['correct_declines'],result['inconclusive_declines']),(0,1))
        self.assertEqual(result['cases'][0]['receipt_failures'],1)

    def test_metric_calculation_does_not_modify_discovery_or_truth(self):
        run=self.run_data([self.account('quietforest','high')]);truth=self.truth(['https://github.com/quietforest'])
        originals=deepcopy((run,truth));metrics([run],truth)
        self.assertEqual((run,truth),originals)
