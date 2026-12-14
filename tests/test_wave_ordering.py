import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from unincognito.engine import Engine, handle_distance
from unincognito.platform_registry import platforms
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store


class WaveOrderingTests(unittest.TestCase):
    def test_order_is_saved_before_probes_and_budget_preserves_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); store=Store(root/'db')
            store.confirm('subject','Synthetic Person',{'occupation':'Student','city':'Example'},True,True)
            engine=Engine(store,'subject',root/'cache','offline',budget=2)
            response=Response('https://github.com/akshaydamle',200,'test',{},'2026-01-01T00:00:00Z','ok')
            seed=engine.add('https://github.com/akshaydamle',engine.root,'seed',response,'seed',0);seed.provided_seed=True
            for name in ('akshaydamle23','akamoha','codezxswin'):
                node=engine.add('https://github.com/'+name,seed.url,'crosslink',response,'profile',1)
                engine.pages[node.url]=Page(node.url,response)
            observed=[]
            async def probe(node,probes_only=False,platform_filter=None,resume=False):
                observed.append((node.handle,platform_filter,[row['handle'] for row in engine.result()['wave2_queue_ordered']]))
                engine.handles.add(node.handle)
                if len(observed)==2:engine.net.used=engine.net.budget
            with patch.object(engine,'async_probe_handle',side_effect=probe), \
                 patch.object(engine,'async_context_gate',AsyncMock(return_value=True)):
                asyncio.run(engine.async_handle_waves())
            queue=engine.result()['wave2_queue_ordered']
            self.assertEqual({row['handle'] for row in queue},{'akshaydamle23','akamoha','codezxswin'})
            self.assertEqual(queue[-1]['handle'],'akshaydamle23')
            self.assertTrue(all(row['distance']>0.5 for row in queue[:2]))
            self.assertEqual([call[0] for call in observed],[row['handle'] for row in queue[:2]])
            self.assertTrue(all(call[1] is None and call[2]==[row['handle'] for row in queue] for call in observed))
            self.assertTrue(any('budget' in note for note in engine.notes))

    def test_normalized_distance(self):
        self.assertEqual(handle_distance('akshaydamle','akshaydamle'),0)
        self.assertLess(handle_distance('akshaydamle23','akshaydamle'),0.3)
        self.assertGreater(handle_distance('codezxswin','akshaydamle'),0.5)

    def test_full_pass_covers_registry_platforms(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); store=Store(root/'db')
            store.confirm('subject','Synthetic Person',{'occupation':'Student','city':'Example'},True,True)
            engine=Engine(store,'subject',root/'cache','offline',budget=200)
            url='https://github.com/akamoha'
            source=Response(url,200,'Synthetic',{},'2026-01-01T00:00:00Z','ok')
            node=engine.add(url,engine.root,'seed',source,'profile',0);engine.pages[url]=Page(url,source)
            async def missing(target):
                return Page(target,Response(target,404,'missing',{},'2026-01-01T00:00:00Z','absent'))
            with patch.object(engine.providers,'async_profile',side_effect=missing):
                asyncio.run(engine.async_probe_handle(node,probes_only=True))
            self.assertTrue(engine.platform_probes)
            self.assertTrue(all(item['platform'] in {p.id for p in platforms()} for item in engine.platform_probes))
            self.assertTrue(any(item['platform']=='x' and item['state']=='skipped-by-kind' for item in engine.platform_probes))
            self.assertTrue(any(item['platform']=='kaggle' for item in engine.platform_probes))

if __name__=='__main__': unittest.main()
