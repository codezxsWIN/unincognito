import asyncio
from copy import deepcopy
import json
import io
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.expansion import validate_expansion
from unincognito.model import Candidate
from unincognito.net import Response,run_sync
from unincognito.providers import Page
from unincognito.store import Store


class DeepDiveTests(unittest.TestCase):
    def test_registry_service_ids_do_not_trigger_username_searches_or_profile_fanout(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory)
            engine=Engine(store,'self',root/'cache','offline')
            node=Candidate('https://orcid.org/0000-0001-2345-678X',state='ok')
            with patch.object(engine.providers,'async_search',AsyncMock()) as search,patch.object(engine.providers,'async_profile',AsyncMock()) as profiles:
                engine.probe_handle(node)
            search.assert_not_awaited();profiles.assert_not_awaited()
            self.assertTrue(any('not a transferable username' in note for note in engine.notes))

    def test_unresolved_alternative_cannot_make_a_handle_look_rare(self):
        for unresolved in (False,True):
            with self.subTest(unresolved=unresolved),tempfile.TemporaryDirectory() as directory:
                store,root,previous,seed=self.prepare(directory)
                engine=Engine(store,'self',root/'cache','offline')
                origin=Candidate(seed,state='ok');engine.nodes[seed]=origin
                receipt=Response(seed,200,'distinctalias',{},'2026-11-15','ok');engine.pages[seed]=Page(seed,receipt)
                async def profile(url):
                    state='ok' if url=='https://dev.to/distinctalias' else 'unknown' if unresolved and url=='https://gitlab.com/distinctalias' else 'absent'
                    return Page(url,Response(url,200 if state=='ok' else 0 if state=='unknown' else 404,'profile',{},'2026-11-15',state))
                with patch.object(engine.providers,'async_search',AsyncMock(return_value=(receipt,[{'url':'https://dev.to/distinctalias','title':'distinctalias'}]))),patch.object(engine.providers,'async_profile',AsyncMock(side_effect=profile)):
                    engine.probe_handle(origin)
                handles=[e for e in engine.nodes['https://dev.to/distinctalias'].evidence if e.mechanism=='handle']
                self.assertTrue(handles);self.assertEqual(handles[0].hard,not unresolved)

    def test_cli_runs_real_offline_expansion_and_exports_its_ledger(self):
        from unincognito.cli import main
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory);out=root/'expanded.json';printed=io.StringIO()
            with contextlib.redirect_stdout(printed),patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted network')):
                status=main(['--data',str(root/'db'),'deep-dive','original','--profile',seed,
                    '--confirm-own-profile','--cache',str(root/'cache'),'--out',str(out)])
            self.assertEqual(status,0)
            result=json.loads(out.read_text())
            self.assertEqual(result['expansion']['request_budget'],150)
            self.assertTrue(result['expansion_ledger']['findings'])
            self.assertEqual(store.run(result['run_id'])['expansion_ledger'],result['expansion_ledger'])
            self.assertEqual(store.run('original'),previous)

    def test_explicit_deep_dive_stops_when_fetched_profile_lacks_subject_context(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory)
            engine=Engine(store,'self',root/'cache','offline',budget=150,
                expansion_from=previous,expansion_seed=seed,expansion_confirmed=True,expansion_id='namesake-dive')
            body=json.dumps({'login':'distinctalias','type':'User','name':'Different Person','bio':'Physician at Generic Hospital','blog':'https://dev.to/distinctalias'})
            engine.net.put(Response('https://api.github.com/users/distinctalias',200,body,{'content-type':'application/json'},'2026-11-15T00:00:00+00:00','ok'))
            with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted network')):
                result=engine.run()
            selected=next(node for node in result['graph']['nodes'] if node['url']==seed)
            self.assertEqual(selected['namesake_status'],'excluded')
            self.assertEqual(selected['score'],0)
            self.assertIn('Neither the supplied name nor a context token',selected['namesake_reason'])
            self.assertNotIn('https://dev.to/distinctalias',[node['url'] for node in result['graph']['nodes']])
            self.assertEqual(result['expansion_ledger']['findings'],[])
            self.assertEqual(result['requests'],0)

    def test_cli_missing_profile_confirmation_refuses_before_engine_creation(self):
        from unincognito.cli import main
        with tempfile.TemporaryDirectory() as directory,contextlib.redirect_stderr(io.StringIO()),patch('unincognito.cli.Engine') as engine:
            with self.assertRaises(SystemExit) as rejected:
                main(['--data',directory,'deep-dive','original','--profile','https://github.com/alias'])
            self.assertEqual(rejected.exception.code,2);engine.assert_not_called()

    def prepare(self,directory):
        root=Path(directory);store=Store(root/'db')
        store.confirm('self','Example Adult',{'occupation':'Student','college':'Example College'},True,True,self_owned=True)
        engine=Engine(store,'self',root/'cache','offline')
        source=Response('https://example.org/source',200,'Public link to distinctalias',{},'2026-11-15T00:00:00+00:00','ok')
        node=engine.add('https://github.com/distinctalias',engine.root,'seed',source,'Public link to distinctalias',4)
        node.state='unknown'
        previous=engine.result(final=True)
        previous.update(run_id='original',requests=150,elapsed_seconds=240)
        store.save_run('original','self',previous)
        body=json.dumps({'login':'distinctalias','type':'User','name':'Example Adult','bio':'Student at Example College','blog':'https://dev.to/distinctalias'})
        engine.net.put(Response('https://api.github.com/users/distinctalias',200,body,{'content-type':'application/json'},'2026-11-15T00:00:00+00:00','ok'))
        engine.net.put(Response('https://api.github.com/users/distinctalias/social_accounts',200,'[]',{},'2026-11-15T00:00:00+00:00','ok'))
        engine.net.put(Response('https://dev.to/api/users/by_username?url=distinctalias',200,'{"username":"distinctalias","name":"Example Adult","summary":"Student at Example College"}',{},'2026-11-15T00:00:00+00:00','ok'))
        return store,root,previous,node.url

    def test_approved_node_at_old_hop_limit_expands_with_fresh_budget_and_separate_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory);original=deepcopy(previous);snapshots=[]
            engine=Engine(store,'self',root/'cache','offline',budget=150,progress=lambda result:snapshots.append(deepcopy(result)),
                expansion_from=previous,expansion_seed=seed,expansion_confirmed=True,expansion_id='dive-one')
            self.assertEqual(engine.net.budget,150);self.assertEqual(engine.prior_requests,0)
            self.assertLess(engine.result()['elapsed_seconds'],2)
            self.assertEqual(engine.max_hops,8);self.assertEqual(engine.max_nodes,46)
            with patch.object(engine.providers,'async_discover',AsyncMock()) as names,patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted network')):
                result=engine.run();names.assert_not_awaited()
            self.assertEqual(previous,original)
            target=next(node for node in result['graph']['nodes'] if node['url']=='https://dev.to/distinctalias')
            self.assertEqual(target['hop'],5);self.assertEqual(target['state'],'ok')
            self.assertEqual(result['requests'],0);self.assertEqual(result['expansion']['previous_run_requests'],150)
            self.assertEqual(result['expansion']['request_budget'],150)
            ledger=result['expansion_ledger']
            self.assertEqual(ledger['seed_discovery_evidence'],previous['graph']['edges'])
            self.assertEqual(ledger['seed_discovery_facts'],previous['graph']['nodes'][0]['facts'])
            self.assertTrue(any(edge['target']==target['url'] and 'blog' in edge['quote'] for edge in ledger['findings']))
            self.assertTrue(ledger['probe_records']);self.assertTrue(snapshots)
            self.assertEqual(next(n for n in result['graph']['nodes'] if n['url']==seed)['deep_dive_ids'],['dive-one'])
            self.assertTrue(any(s['state']=='loading' and any(n['url']==target['url'] and n['state']=='ok' for n in s['graph']['nodes']) for s in snapshots))
            store.save_run('dive-one','self',result)
            self.assertEqual(store.expansions('self',seed)[0]['run_id'],'dive-one')

    def test_ownership_confirmation_does_not_increase_confidence_before_new_observations(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory)
            engine=Engine(store,'self',root/'cache','offline',expansion_from=previous,expansion_seed=seed,expansion_confirmed=True)
            after=engine.result()['graph']['nodes'][0]
            before=previous['graph']['nodes'][0]
            self.assertEqual(after['score'],before['score']);self.assertEqual(after['evidence'],before['evidence'])

    def test_wrong_subject_foreign_url_changed_role_and_missing_tick_refuse_before_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory)
            cases=[dict(expansion_seed='https://github.com/not-discovered',expansion_confirmed=True),
                dict(expansion_seed=seed,expansion_confirmed=False),
                dict(expansion_seed=seed,expansion_confirmed=True,occupation='Physician')]
            for kwargs in cases:
                with self.subTest(kwargs=kwargs),patch('unincognito.engine.Transport') as transport,self.assertRaises((ValueError,PermissionError)):
                    Engine(store,'self',root/'cache','offline',expansion_from=previous,**kwargs)
                transport.assert_not_called()
            changed=dict(previous,consent_sha256='0'*64)
            with self.assertRaises(PermissionError):validate_expansion(changed,store.subject('self'),'offline',seed,True)

    def test_two_branches_from_same_saved_graph_keep_per_node_history_and_replay_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory)
            for run_id in ('branch-one','branch-two'):
                result=Engine(store,'self',root/'cache','offline',disabled=('handle','email','domain','proof','crosslink'),
                    expansion_from=previous,expansion_seed=seed,expansion_confirmed=True,expansion_id=run_id).run()
                store.save_run(run_id,'self',result)
            self.assertEqual({entry['run_id'] for entry in store.expansions('self',seed)},{'branch-one','branch-two'})
            first=store.run('branch-one');second=store.run('branch-two')
            self.assertEqual(first['expansion']['parent_run_id'],'original')
            self.assertEqual(second['expansion']['parent_run_id'],'original')
            self.assertNotEqual(first['expansion']['id'],second['expansion']['id'])
            self.assertEqual(store.expansions('self','https://github.com/another'),[])

    def test_interrupted_deep_dive_marks_history_and_retains_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,seed=self.prepare(directory)
            engine=Engine(store,'self',root/'cache','offline',expansion_from=previous,expansion_seed=seed,expansion_confirmed=True,expansion_id='interrupted-dive')
            snapshot=engine.result();store.save_run('interrupted-dive','self',snapshot)
            store.interrupt_pending_runs()
            saved=store.run('interrupted-dive')
            self.assertEqual(saved['expansion']['state'],'interrupted')
            self.assertEqual(saved['expansion_ledger'],snapshot['expansion_ledger'])
            self.assertEqual(store.expansions('self',seed)[0]['state'],'interrupted')

    def test_probe_graph_updates_before_the_slowest_platform_returns(self):
        async def exercise(directory):
            store,root,previous,seed=self.prepare(directory)
            gate=asyncio.Event();observed=[];snapshots=[]
            def progress(result):
                snapshots.append(result)
                if any(n['url']=='https://dev.to/distinctalias' and n['state']=='ok' for n in result['graph']['nodes']) and not gate.is_set():
                    observed.append('fast account visible before slow completion');gate.set()
            engine=Engine(store,'self',root/'cache','offline',progress=progress)
            origin=Candidate(seed,state='ok');engine.nodes[seed]=origin
            response=Response(seed,200,'distinctalias',{},'2026-11-15','ok');engine.pages[seed]=Page(seed,response)
            async def profile(url):
                if url=='https://gitlab.com/distinctalias':await gate.wait()
                state='ok' if url=='https://dev.to/distinctalias' else 'absent'
                return Page(url,Response(url,200 if state=='ok' else 404,'profile',{},'2026-11-15',state),name='Alias')
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,[]))),patch.object(engine.providers,'async_profile',AsyncMock(side_effect=profile)):
                await asyncio.wait_for(engine.async_probe_handle(origin),5)
            self.assertEqual(len(observed),1)
            self.assertGreater(len(snapshots),1)
        with tempfile.TemporaryDirectory() as directory:run_sync(exercise(directory))
