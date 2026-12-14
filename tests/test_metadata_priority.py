"""Scheduling contracts; live adapter acceptance is verified separately."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'


class MetadataPriorityTests(unittest.TestCase):
    def prepare(self,directory):
        root=Path(directory);store=Store(root/'db')
        store.enroll_digest('s','Synthetic Person',{'occupation':'Student'},'a'*64,'synthetic unit test',
            True,STAMP,synthetic=True,seed_profiles=['https://github.com/anchor'])
        engine=Engine(store,'s',root/'cache','offline',use_prior_hints=False)
        response=Response('https://api.github.com/users/anchor',200,'Public profile',{},STAMP,'ok')
        seed=engine.add('https://github.com/anchor',engine.root,'seed',response,'Provided profile',0)
        seed.provided_seed=True;seed.state='ok';page=Page(seed.url,response,name='Synthetic Person')
        engine.pages[seed.url]=page;engine.hub_profile_content[seed.url]=[]
        return engine,seed,page

    def test_commits_and_attestations_precede_broad_handle_probes(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,seed,page=self.prepare(directory);order=[]
            async def commits(handle):order.append('commits');return []
            async def proof(node):order.append('proof')
            async def domain(node):order.append('domain')
            async def probes(node,**options):order.append('handle-probes')
            with patch.object(engine.providers,'async_repository_content',AsyncMock(return_value=[])), \
                 patch.object(engine.providers,'async_commits',side_effect=commits), \
                 patch.object(engine,'async_keybase_reverse',side_effect=proof), \
                 patch.object(engine,'async_domain_records',side_effect=domain), \
                 patch.object(engine,'async_probe_handle',side_effect=probes):
                asyncio.run(engine.async_expand(seed,page))
            self.assertEqual(order,['commits','proof','domain','handle-probes'])

    def test_seeded_run_finishes_discovered_metadata_before_seed_and_wave_probes(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,seed,_=self.prepare(directory);order=[]
            async def queue(**options):order.append(('metadata' if options.get('defer_handle_probes') or options.get('declarations_only') else 'queue',options))
            async def probes(node,**options):order.append(('seed-probes',options))
            async def waves():order.append(('waves',{}))
            with patch.object(engine,'async_seed',AsyncMock()), \
                 patch.object(engine,'async_hub_first',AsyncMock()), \
                 patch.object(engine,'async_recheck_namesake_hints',AsyncMock()), \
                 patch.object(engine,'async_read_evidence_pages',AsyncMock()), \
                 patch.object(engine,'async_process_documents',AsyncMock()), \
                 patch.object(engine,'async_seed_name_search',AsyncMock()), \
                 patch.object(engine,'async_process_queue',side_effect=queue), \
                 patch.object(engine,'async_probe_handle',side_effect=probes), \
                 patch.object(engine,'async_handle_waves',side_effect=waves):
                asyncio.run(engine.async_run_phases())
            seed_probe=next(i for i,item in enumerate(order) if item[0]=='seed-probes')
            wave_probe=next(i for i,item in enumerate(order) if item[0]=='waves')
            self.assertTrue(any(kind=='metadata' and options.get('seed_only') for kind,options in order[:seed_probe]))
            self.assertTrue(any(kind=='metadata' and options.get('anchored_only') for kind,options in order[:seed_probe]))
            self.assertLess(seed_probe,wave_probe)
            self.assertEqual(engine.net.budget,engine.request_limit)
            self.assertEqual(engine.net.http_attempts,[])
