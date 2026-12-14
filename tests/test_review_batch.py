import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from unincognito.evaluation import evaluate
from unincognito.store import Store


class BatchBriefTests(unittest.TestCase):
    def test_every_subject_brief_is_checked_before_any_live_batch_engine_starts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('a-valid','Consenting Adult',{'college':'Example College','occupation':'Student'},True,True,self_owned=True)
            store.confirm('b-incomplete','Another Adult',{'college':'Example College'},True,True,self_owned=True)
            truth=root/'truth.json';truth.write_text(json.dumps({'synthetic':False,'subjects':{'a-valid':{'accounts':[]},'b-incomplete':{'accounts':[]}}}))
            with patch('unincognito.evaluation.Engine') as engine,self.assertRaises(ValueError):
                evaluate(store,truth,root/'cache','live',root/'out')
            engine.assert_not_called()
