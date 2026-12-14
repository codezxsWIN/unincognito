"""Ablation scheduling contracts; these checks do not claim live adapter proof."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

from unincognito.engine import Engine
from unincognito.evaluation import evaluate
from unincognito.model import MECHANISMS
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'


class MechanismIsolationTests(unittest.TestCase):
    def prepare(self,directory,disabled=(),**options):
        root=Path(directory);store=Store(root/'db')
        store.enroll_digest('subject','Synthetic Person',{'occupation':'Student','city':'Example'},
            'a'*64,'synthetic unit test',True,STAMP,synthetic=True,seed_profiles=['https://github.com/synthetic'])
        engine=Engine(store,'subject',root/'cache','offline',disabled=disabled,**options)
        return engine

    def seed(self,engine,url):
        response=Response(url,200,'Synthetic Person: Student in Example',{},STAMP,'ok')
        node=engine.add(url,engine.root,'seed',response,'Provided starting profile',0)
        node.provided_seed=True
        page=Page(url,response,name='Synthetic Person',text=response.body)
        engine.pages[node.url]=page
        return node,page

    def test_domain_ablation_never_requests_rdap_from_wave_scheduler(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.prepare(directory,('domain','handle'),use_prior_hints=False)
            self.seed(engine,'https://person.example/')
            with patch.object(engine.providers,'async_domain_registration',AsyncMock(side_effect=AssertionError('disabled domain lookup'))) as rdap:
                asyncio.run(engine.async_handle_waves())
            rdap.assert_not_awaited()
            self.assertFalse(any(row.get('kind')=='domain_registration' for row in engine.evidence_pages.values()))

    def test_handle_ablation_does_not_inspect_or_schedule_handle_waves(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.prepare(directory,('handle',),use_prior_hints=False)
            owner,page=self.seed(engine,'https://github.com/synthetic')
            engine.add('https://codeberg.org/independent-alias',owner.url,'crosslink',page.response,'A public mention',1)
            with patch.object(engine,'async_inspect',AsyncMock(side_effect=AssertionError('disabled handle inspection'))) as inspect:
                asyncio.run(engine.async_handle_waves())
            inspect.assert_not_awaited()
            self.assertEqual(engine.wave2_queue_ordered,[]);self.assertEqual(engine.wave3_queue_ordered,[])
            self.assertEqual(engine.wave_probe_queue,[])
            self.assertIn('Handle reuse disabled',engine.wave3_reason)

    def test_crosslink_ablation_does_not_fetch_hub_or_linked_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.prepare(directory,('crosslink',))
            node,page=self.seed(engine,'https://github.com/synthetic')
            page.links=[('https://person.example/','My website',True)]
            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=AssertionError('disabled hub fetch'))) as fetch, \
                 patch.object(engine.providers,'async_profile_content',AsyncMock(side_effect=AssertionError('disabled README hub fetch'))) as content:
                asyncio.run(engine.async_hub_first())
            fetch.assert_not_awaited();content.assert_not_awaited()
            self.assertEqual(list(engine.nodes),[node.url])

    def test_history_free_policy_does_not_consult_any_saved_investigation(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.prepare(directory,MECHANISMS,use_prior_hints=False)
            with patch.object(engine.store,'prior_linked_sources',side_effect=AssertionError('read prior post edges')), \
                 patch.object(engine.store,'prior_observed_web_urls',side_effect=AssertionError('read prior web leads')), \
                 patch.object(engine.store,'prior_namesake_profile_urls',side_effect=AssertionError('read prior namesakes')):
                asyncio.run(engine.async_read_evidence_pages())
                asyncio.run(engine.async_handle_waves())
                asyncio.run(engine.async_recheck_namesake_hints())
            self.assertFalse(engine.use_prior_hints)

    def test_evaluator_runs_all_seven_variants_without_saved_history(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.prepare(directory)
            truth=Path(directory)/'truth.json'
            truth.write_text(json.dumps({'synthetic':True,'subjects':{'subject':{'accounts':[]}}}),encoding='utf-8')
            with patch.object(engine.store,'prior_linked_sources',side_effect=AssertionError('evaluator read prior edges')), \
                 patch.object(engine.store,'prior_observed_web_urls',side_effect=AssertionError('evaluator read prior web leads')), \
                 patch.object(engine.store,'prior_namesake_profile_urls',side_effect=AssertionError('evaluator read prior namesakes')), \
                 patch('httpx.AsyncClient.send',side_effect=AssertionError('offline evaluator attempted HTTP')):
                result=evaluate(engine.store,truth,engine.net.cache,'offline',Path(directory)/'evaluation')
            self.assertEqual(set(result['runs']),{'full','name_only',*('without_'+m for m in MECHANISMS)})
            self.assertFalse(result['history_hints_used'])
            self.assertTrue(all(not run['use_prior_hints'] for runs in result['runs'].values() for run in runs))
            self.assertTrue(all(not run['http_attempts'] for runs in result['runs'].values() for run in runs))
            # Missing observations remain missing: this policy test cannot pass a replay-completeness gate.
            self.assertFalse(result['metrics']['full']['replay_complete'])

    def test_each_disabled_mechanism_rejects_its_discovery_edges(self):
        for mechanism in MECHANISMS:
            with self.subTest(mechanism=mechanism),tempfile.TemporaryDirectory() as directory:
                engine=self.prepare(directory,(mechanism,))
                source=Response('https://github.com/synthetic',200,'Published account',{},STAMP,'ok')
                candidate=engine.add('https://github.com/independent-alias',engine.root,mechanism,source,'Published account',1)
                self.assertIsNone(candidate);self.assertFalse(engine.nodes)

    def test_evaluator_rejects_corpus_mutation_before_reporting_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.prepare(directory)
            truth=Path(directory)/'truth.json';out=Path(directory)/'evaluation'
            truth.write_text(json.dumps({'synthetic':True,'subjects':{'subject':{'accounts':[]}}}),encoding='utf-8')
            original=Engine.run
            def mutate_after_actual_replay(current):
                result=original(current)
                (current.net.cache/'unexpected-write.txt').write_text('A replay must not add this',encoding='utf-8')
                return result
            with patch.object(Engine,'run',mutate_after_actual_replay),self.assertRaisesRegex(RuntimeError,'frozen response corpus'):
                evaluate(engine.store,truth,engine.net.cache,'offline',out)
            self.assertFalse((out/'evaluation.json').exists())
            self.assertFalse((out/'REPORT.md').exists())
