import contextlib
import io
import tempfile
import unittest
from unittest.mock import patch
from unincognito.cli import main
from unincognito.store import Store


class ReviewCliTests(unittest.TestCase):
    def test_live_name_without_role_refuses_before_engine_or_network_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).confirm('self','Consenting Adult',{'college':'Example College'},True,True,self_owned=True)
            with patch('unincognito.cli.Engine') as engine,contextlib.redirect_stderr(io.StringIO()):
                status=main(['--data',directory,'scan','self','--mode','live'])
            self.assertEqual(status,2);engine.assert_not_called()

    def test_review_requires_explicit_profile_decision_before_engine_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            Store(directory).confirm('self','Consenting Adult',{'college':'Example College','occupation':'Student'},True,True,self_owned=True)
            with patch('unincognito.cli.Engine') as engine,contextlib.redirect_stderr(io.StringIO()):
                status=main(['--data',directory,'scan','self','--mode','live','--review-run','waiting'])
            self.assertEqual(status,2);engine.assert_not_called()
