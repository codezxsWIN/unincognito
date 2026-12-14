import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.providers import Page
from unincognito.store import Store

class ExpansionScopeTests(unittest.TestCase):
    def test_inaccessible_uncorroborated_hit_does_not_fan_out_guesses(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,r,node=self.setup_engine(directory)
            r.state='blocked'
            page=Page(node.fetch_url,r,name='Consenting Adult')
            with patch.object(engine,'async_read_profile_evidence',AsyncMock()),patch.object(engine,'async_probe_handle',AsyncMock()) as probes:
                run_sync(engine.async_expand(node,page))
            probes.assert_not_awaited()

    def setup_engine(self,directory):
        root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{'college':'Example College'},True,True)
        engine=Engine(store,'self',root/'cache','offline')
        r=Response('https://api.github.com/users/nameCollision',200,'profile',{},'2026-01-01','ok')
        node=engine.add('https://github.com/nameCollision',engine.root,'seed',r,'Consenting Adult',0);node.state='ok'
        return engine,r,node

    def test_uncorroborated_readable_hit_follows_only_published_links(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,r,node=self.setup_engine(directory)
            page=Page(node.fetch_url,r,name='Consenting Adult',links=[('https://youtube.com/@publicAlias','My channel',True)],emails=['public@example.org'])
            with patch.object(engine,'async_probe_handle',AsyncMock()) as probes,patch.object(engine.providers,'async_commits',AsyncMock()) as commits:
                run_sync(engine.async_expand(node,page))
            probes.assert_not_awaited();commits.assert_not_awaited()
            self.assertIn('https://youtube.com/@publicAlias',engine.nodes)
            self.assertFalse(engine.anchored_reader_path(engine.nodes['https://youtube.com/@publicAlias']))

    def test_owned_seed_still_runs_nonlexical_handle_pivots(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,r,node=self.setup_engine(directory);node.provided_seed=True
            page=Page(node.fetch_url,r,name='Operator supplied seed')
            with patch.object(engine,'async_probe_handle',AsyncMock()) as probes,patch.object(engine.providers,'async_commits',AsyncMock(return_value=[])),patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[])):
                run_sync(engine.async_expand(node,page))
            probes.assert_awaited_once_with(node)

    def test_uncorroborated_hit_reads_public_profile_fields_before_pivot_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,r,node=self.setup_engine(directory)
            engine.unconfirmed_email_targets.add(node.url)
            page=Page(node.fetch_url,r,name='Consenting Adult')
            extra=Page(node.fetch_url,r,links=[('https://youtube.com/@publishedAlias','Published social field',True)])
            with patch.object(engine.providers,'async_profile_content',AsyncMock(return_value=[extra])) as content,patch.object(engine,'async_probe_handle',AsyncMock()) as probes,patch.object(engine,'async_pivot_email',AsyncMock()) as emails:
                run_sync(engine.async_expand(node,page))
            content.assert_awaited_once_with(node.handle)
            probes.assert_not_awaited();emails.assert_not_awaited()
            self.assertIn('https://youtube.com/@publishedAlias',engine.nodes)
