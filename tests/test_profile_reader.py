import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.store import Store
from unincognito.public_reader import page_records
from test_public_reader import opened,response

class ProfileReaderTests(unittest.TestCase):
    def engine(self,directory):
        root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{'college':'Example College'},True,True)
        return Engine(store,'self',root/'cache','offline')

    def test_contextual_profile_rendering_adds_published_changed_alias_and_personal_site(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);url='https://linkedin.com/in/consenting-adult'
            r=response([opened(url,'Consenting Adult\nExample College\nMy GitHub: https://github.com/unrelatedAlias\nWebsite: https://portfolio.example.org')])
            node=engine.add(url,engine.root,'seed',r,'Consenting Adult',0);node.state='unknown'
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(r,page_records(r,url)))):
                run_sync(engine.async_read_profile_evidence(node))
            child=engine.nodes['https://github.com/unrelatedalias']
            self.assertEqual(child.fetch_url,'https://github.com/unrelatedAlias')
            self.assertFalse(child.evidence[0].hard)
            self.assertEqual(child.evidence[0].observation_type,'provider_rendered_page')
            self.assertIn('https://portfolio.example.org',engine.nodes)
            self.assertEqual(node.state,'unknown')
            self.assertTrue(any(e.mechanism=='context' for e in node.evidence))

    def test_namesake_without_context_is_retained_without_expansion(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);url='https://linkedin.com/in/consenting-adult'
            r=response([opened(url,'Consenting Adult\nDifferent College\nMy GitHub: https://github.com/anotherPerson')])
            node=engine.add(url,engine.root,'seed',r,'Consenting Adult',0)
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(r,page_records(r,url)))):
                run_sync(engine.async_read_profile_evidence(node))
            self.assertNotIn('https://github.com/anotherperson',engine.nodes)
            self.assertIn(url,engine.evidence_pages)

    def test_owned_source_can_link_different_alias_without_name_match(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);url='https://links.example.org'
            r=response([opened(url,'My YouTube: https://youtube.com/@entirelyDifferent')])
            node=engine.add(url,engine.root,'seed',r,'Operator owned seed',0);node.provided_seed=True
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(r,page_records(r,url)))):
                run_sync(engine.async_read_profile_evidence(node))
            self.assertIn('https://youtube.com/@entirelyDifferent',engine.nodes)

    def test_guessed_probe_is_not_read_and_reader_budget_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);r=Response('https://example.org',403,'blocked',{},'2026-01-01','blocked')
            node=engine.add('https://x.com/guessedAlias',engine.root,'handle',r,'probe',1)
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(None,[]))) as read:
                run_sync(engine.async_read_profile_evidence(node));read.assert_not_called()
                for i in range(10):run_sync(engine.read_public_page('https://example.org/'+str(i)))
                self.assertEqual(read.await_count,6)

    def test_outgoing_claims_on_another_linked_page_do_not_inherit_ownership(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);url='https://links.example.org';other='https://person.example.org'
            r=response([opened(url,'An interesting page: '+other),opened(other,'My GitHub: https://github.com/somebodyElse')])
            node=engine.add(url,engine.root,'seed',r,'owned',0);node.provided_seed=True
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(r,page_records(r,url)))):
                run_sync(engine.async_read_profile_evidence(node))
            self.assertNotIn('https://github.com/somebodyelse',engine.nodes)
            self.assertIn(other,engine.evidence_pages)
