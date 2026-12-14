"""The whole scan deadline covers awaited work outside individual HTTP requests."""
import asyncio
from pathlib import Path
import tempfile
import time
import unittest

from unincognito.engine import Engine
from unincognito.model import Candidate
from unincognito.net import run_sync
from unincognito.store import Store


class DeadlineTests(unittest.TestCase):
    def test_deadline_cancels_phase_work_and_retains_queued_coverage(self):
        class WaitingEngine(Engine):
            async def async_seed(self):
                node=Candidate('https://github.com/example-alias',state='pending')
                self.nodes[node.url]=node
                self.wave2_queue_ordered=[dict(handle=node.handle,parent=node.url)]
                self.wave_probe_queue=[dict(handle=node.handle,parent=node.url,wave=2)]
                try:await asyncio.sleep(30)
                finally:self.phase_cancelled=True
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('adult','Example Adult',{},True,True)
            engine=WaitingEngine(store,'adult',Path(directory)/'cache','offline')
            engine.time_limit=engine.net.time_limit=1
            started=time.monotonic();result=engine.run();elapsed=time.monotonic()-started
            self.assertLess(elapsed,3)
            self.assertTrue(engine.phase_cancelled)
            self.assertEqual(result['stage'],'Scan deadline exhausted')
            self.assertEqual(result['wave3_reason'],'Scan deadline exhausted')
            self.assertEqual(result['wave2_queue_ordered'],engine.wave2_queue_ordered)
            self.assertTrue(result['coverage_matrix'])
            self.assertTrue(all(row['result']=='deadline_exhausted' for row in result['coverage_matrix']))
            self.assertEqual(result['http_attempts'],[])
            self.assertTrue(any('unfinished' in note for note in result['notes']))

    def test_unrelated_timeout_errors_remain_visible(self):
        class FailingEngine(Engine):
            async def async_seed(self):raise TimeoutError('An internal operation failed')
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('adult','Example Adult',{},True,True)
            engine=FailingEngine(store,'adult',Path(directory)/'cache','offline')
            with self.assertRaisesRegex(TimeoutError,'internal operation'):engine.run()
