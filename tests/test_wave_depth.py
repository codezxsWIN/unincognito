import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store


class WaveDepthTests(unittest.TestCase):
    def exercise(self,three_waves=False,exhaust=False):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        root=Path(directory.name);store=Store(root/'db')
        store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Example'},True,True)
        engine=Engine(store,'s',root/'cache','offline',budget=20)
        response=Response('https://github.com/start',200,'Synthetic',{},'2026-01-01T00:00:00Z','ok')
        seed=engine.add(response.url,engine.root,'seed',response,'seed',0);seed.provided_seed=True;engine.handles.add(seed.handle)
        first=engine.add('https://github.com/first',seed.url,'crosslink',response,'first',1);engine.pages[first.url]=Page(first.url,response)
        if exhaust:
            second=engine.add('https://github.com/start22',seed.url,'crosslink',response,'other',1);engine.pages[second.url]=Page(second.url,response)
        called=[]
        async def probe(node,probes_only=False,**kwargs):
            called.append(node.handle);engine.handles.add(node.handle)
            if node.handle=='first':
                child=engine.add('https://github.com/second',node.url,'crosslink',response,'second',2);engine.pages[child.url]=Page(child.url,response)
                if exhaust:engine.net.used=engine.net.budget
            elif node.handle=='second' and three_waves:
                child=engine.add('https://github.com/third',node.url,'crosslink',response,'third',3);engine.pages[child.url]=Page(child.url,response)
        with patch.object(engine,'async_probe_handle',side_effect=probe), \
             patch.object(engine,'async_context_gate',AsyncMock(return_value=True)):
            asyncio.run(engine.async_handle_waves())
        return engine,called

    def test_three_wave_cascade_reaches_depth_three(self):
        engine,called=self.exercise(three_waves=True)
        self.assertEqual(engine.nodes['https://github.com/third'].hop,3)
        self.assertEqual(called,['first','second'])
        self.assertEqual([q['handle'] for q in engine.wave3_queue_ordered],['second'])

    def test_two_wave_cascade_stops_at_depth_two(self):
        engine,called=self.exercise()
        self.assertEqual(max(n.hop for n in engine.nodes.values()),2)
        self.assertEqual(called,['first','second'])

    def test_wave_two_exhaustion_logs_wave_three_without_probing(self):
        engine,called=self.exercise(exhaust=True)
        self.assertEqual(called,['first'])
        self.assertEqual([q['handle'] for q in engine.wave3_queue_ordered],['second'])
        self.assertIn('budget exhausted',engine.wave3_reason)
        self.assertTrue(any(row['handle']=='second' and row['result']=='budget_exhausted' for row in engine.coverage_matrix()))

if __name__=='__main__':unittest.main()
