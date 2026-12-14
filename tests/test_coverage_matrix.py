import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.platform_registry import platforms
from unincognito.providers import Page
from unincognito.store import Store


class CoverageMatrixTests(unittest.TestCase):
    def test_fetched_source_profile_remains_visible_when_expansion_is_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True)
            engine=Engine(store,'s',root/'cache','offline')
            url='https://github.com/alias';response=Response(url,200,'profile',{},'2026-01-01T00:00:00Z','ok')
            node=engine.add(url,engine.root,'seed',response,'source',0);engine.pages[url]=Page(url,response)
            engine.wave_probe_queue=[dict(handle=node.handle,parent=node.url,wave=2)]
            engine.platform_probes=[dict(handle=node.handle,parent=node.url,platform='github',state='skipped-by-kind',note='Namesake check did not authorize expansion')]
            row=next(r for r in engine.coverage_matrix() if r['platform']=='github')
            self.assertEqual((row['result'],row['http_status'],row['reason']),('ok',200,'Source profile observation'))

    def test_six_handle_queue_and_full_registry_matrix(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Example'},True,True)
            snapshots=[];engine=Engine(store,'s',root/'cache','offline',budget=20,progress=snapshots.append)
            source=Response('https://github.com/seed',200,'seed',{},'2026-01-01T00:00:00Z','ok')
            seed=engine.add(source.url,engine.root,'seed',source,'seed',0);seed.provided_seed=True;engine.handles.add(seed.handle)
            for handle in ('alpha','bravo','charlie','delta','echo','foxtrot'):
                node=engine.add('https://github.com/'+handle,seed.url,'crosslink',source,'link',1)
                engine.pages[node.url]=Page(node.url,source)
            async def missing(url):return Page(url,Response(url,404,'missing',{},'2026-01-01T00:00:00Z','absent'))
            with patch.object(engine.providers,'async_profile',side_effect=missing), \
                 patch.object(engine,'async_context_gate',return_value=True):
                asyncio.run(engine.async_handle_waves())
            result=engine.result();queue=result['wave2_queue_ordered'];matrix=result['coverage_matrix']
            self.assertEqual(len(queue),6)
            self.assertEqual(len(matrix),6*len(platforms()))
            self.assertEqual(len({(row['handle'],row['platform']) for row in matrix}),len(matrix))
            self.assertTrue(all(row['result']!='pending' for row in matrix))
            self.assertTrue(any(len(s['wave2_queue_ordered'])==6 for s in snapshots))
            self.assertEqual(result['limits']['requests'],20)
            self.assertEqual(engine.net.budget,20)

    def test_budget_exhaustion_keeps_unattempted_platform_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('s','Synthetic Person',{'occupation':'Student','city':'Example'},True,True)
            engine=Engine(store,'s',root/'cache','offline',budget=20)
            response=Response('https://github.com/seed',200,'seed',{},'2026-01-01T00:00:00Z','ok')
            seed=engine.add(response.url,engine.root,'seed',response,'seed',0);seed.provided_seed=True;engine.handles.add(seed.handle)
            for handle in ('alpha','bravo'):
                n=engine.add('https://github.com/'+handle,seed.url,'crosslink',response,'link',1);engine.pages[n.url]=Page(n.url,response)
            async def exhaust(node,probes_only=False,**kwargs):engine.handles.add(node.handle);engine.net.used=engine.net.budget
            with patch.object(engine,'async_probe_handle',side_effect=exhaust), \
                 patch.object(engine,'async_context_gate',return_value=True):asyncio.run(engine.async_handle_waves())
            rows=engine.result()['coverage_matrix']
            self.assertEqual(len(rows),2*len(platforms()))
            self.assertTrue(any(row['result']=='budget_exhausted' for row in rows))
            self.assertTrue(all(row['reason'] for row in rows if row['result']=='budget_exhausted'))
            self.assertFalse(any(row['result']=='pending' for row in rows))

if __name__=='__main__':unittest.main()
