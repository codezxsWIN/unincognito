import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.model import Candidate
from unincognito.store import Store


class ProgressSnapshotTests(unittest.TestCase):
    def test_bursts_coalesce_but_forced_queue_checkpoints_and_final_data_are_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('adult','Example Adult',{},True,True)
            snapshots=[]
            engine=Engine(store,'adult',Path(directory)/'cache','offline',progress=snapshots.append)
            with patch('unincognito.engine.time.monotonic',return_value=engine.started):
                self.assertTrue(engine.emit_progress())
                engine.nodes['https://github.com/example-alias']=Candidate('https://github.com/example-alias',state='ok')
                engine.wave2_queue_ordered=[dict(handle='example-alias',distance=.8,tier=0,source='profile')]
                for _ in range(20):self.assertFalse(engine.emit_progress())
                self.assertEqual(len(snapshots),1)
                self.assertTrue(engine.emit_progress(force=True))
                self.assertEqual(snapshots[-1]['wave2_queue_ordered'],engine.wave2_queue_ordered)
                self.assertEqual(snapshots[-1]['graph']['nodes'][0]['url'],'https://github.com/example-alias')
                final=engine.result(final=True)
                self.assertEqual(final['graph'],snapshots[-1]['graph'])
            self.assertEqual(engine.net.http_attempts,[])
