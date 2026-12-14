"""Reuse human decisions while preserving independent machine evidence."""
import json
from pathlib import Path
import tempfile
import unittest

from unincognito.engine import Engine
from unincognito.model import Candidate
from unincognito.net import Response
from unincognito.store import Store

URL='https://github.com/owned-alias'


class RememberedAccountDecisionTests(unittest.TestCase):
    def prepare(self,directory):
        root=Path(directory);store=Store(root/'data')
        subject=store.confirm('s','Example Adult',{'occupation':'Student'},True,True,self_owned=True)
        first=Engine(store,'s',root/'old','offline')
        first.nodes[URL]=Candidate(URL,state='ok',operator_decision='needs_review')
        store.save_run('first','s',first.result(final=True))
        store.confirm_account('first',URL,True)
        return store,subject

    def discover(self,engine):
        response=Response('https://example.org/public-profile',200,'My account: '+URL,{},'2026-01-01T00:00:00Z','ok')
        node=engine.add(URL,engine.root,'crosslink',response,response.body,1)
        engine.recalculate()
        return node

    def test_rediscovered_confirmed_account_is_approved_without_score_inflation(self):
        with tempfile.TemporaryDirectory() as directory:
            store,subject=self.prepare(directory)
            engine=Engine(store,'s',Path(directory)/'new','offline')
            self.assertNotIn(URL,engine.nodes)
            self.assertEqual(engine.net.events,[])
            node=self.discover(engine)
            baseline=Engine(store,'s',Path(directory)/'blind','offline',use_prior_hints=False)
            other=self.discover(baseline)
            self.assertEqual(node.operator_decision,'approved')
            self.assertEqual(node.score,other.score)
            self.assertEqual(node.evidence,other.evidence)
            self.assertEqual(len(node.evidence),1)
            self.assertEqual(len(engine.operator_confirmations),1)

    def test_later_withdrawal_prevents_automatic_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            store,subject=self.prepare(directory)
            store.confirm_account('first',URL,False)
            engine=Engine(store,'s',Path(directory)/'new','offline')
            self.assertNotEqual(self.discover(engine).operator_decision,'approved')
            self.assertFalse(engine.operator_confirmations[0]['confirmed'])

    def test_current_scan_exclusion_is_not_overridden(self):
        with tempfile.TemporaryDirectory() as directory:
            store,subject=self.prepare(directory)
            engine=Engine(store,'s',Path(directory)/'new','offline')
            engine.nodes[URL]=Candidate(URL,operator_decision='excluded')
            self.assertEqual(self.discover(engine).operator_decision,'excluded')

    def test_other_mode_or_subject_is_not_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            store,subject=self.prepare(directory)
            store.confirm('other','Another Adult',{'occupation':'Student'},True,True,self_owned=True)
            other=Engine(store,'other',Path(directory)/'other','offline')
            self.assertEqual(other.operator_confirmations,[])
            saved=store.run('first');saved['mode']='live';store.save_run('first','s',saved)
            self.assertEqual(Engine(store,'s',Path(directory)/'new','offline').operator_confirmations,[])

    def test_changed_consent_and_unbound_or_invalid_records_are_not_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            store,subject=self.prepare(directory)
            saved=store.run('first')
            for updates in ({'consent_sha256':'0'*64},{'subject_id':'other'},
                            {'confirmed':'true'},{'confirmed_at':'not-a-date'},
                            {'consent_sha256':None,'run_id':'wrong-run'}):
                record=dict(saved['operator_confirmations'][0],**updates)
                changed=dict(saved,operator_confirmations=[record]);store.save_run('first','s',changed)
                self.assertEqual(store.prior_account_confirmations('s',subject['consent_sha256'],'offline'),[])
            store.save_run('first','s',saved)
            store.confirm('s','Example Adult',{'occupation':'Student','city':'New City'},True,True,self_owned=True)
            self.assertEqual(Engine(store,'s',Path(directory)/'new','offline').operator_confirmations,[])


if __name__=='__main__':unittest.main()
