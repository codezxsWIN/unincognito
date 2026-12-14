import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.providers import ProfileHTML
from unincognito.store import Store


class IndexedEvidenceTests(unittest.TestCase):
    def test_posts_and_documents_are_retained_without_becoming_accounts(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            response=Response('https://search.example.org',200,'recorded response',{},'2026-01-01T00:00:00Z','ok')
            hits=[{'url':'https://www.linkedin.com/posts/public-alias_test-activity-123','title':'Consenting Adult published a blog','description':''},
                  {'url':'https://docs.example.org/roster.pdf','title':'Consenting Adult report','description':'Consenting Adult 123456789'}]
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,hits))):
                result=run_sync(engine.async_search('"Consenting Adult"',engine.root,'seed',0))
            self.assertEqual(result,[])
            self.assertEqual(engine.nodes,{})
            self.assertEqual(len(engine.result()['evidence_pages']),2)
            self.assertNotIn('123456789',engine.evidence_pages[hits[1]['url']]['quote'])
            self.assertFalse(engine.evidence_pages[hits[0]['url']]['destination_fetched'])
            self.assertEqual(engine.evidence_pages[hits[0]['url']]['source_hash'],response.body_hash)

    def test_linkedin_wrapper_preserves_published_destination_and_original_anchor(self):
        parser=ProfileHTML('https://www.linkedin.com/posts/public-alias_activity-123')
        parser.feed('<a href="https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fmedium.com%2F%40differentAlias%2Farticle-123">Read here</a>')
        self.assertEqual(parser.links[0][0],'https://medium.com/@differentAlias/article-123')
        self.assertIn('linkedin.com/redir/redirect',parser.links[0][1])
        self.assertFalse(parser.links[0][2])

    def test_article_urls_are_retained_separately_from_profile_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            response=Response('https://search.example.org',200,'receipt',{},'2026-01-01','ok')
            url='https://medium.com/@consentingAdult/a-public-article-123'
            hits=[dict(url=url,title='Consenting Adult published an article')]
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,hits))):
                run_sync(engine.async_search('name',engine.root,'seed',0))
            self.assertEqual(engine.evidence_pages[url]['kind'],'indexed_article')
            self.assertEqual(engine.evidence_pages[url]['url'],url)
            self.assertEqual(engine.nodes,{})

    def test_directory_mirror_is_evidence_not_an_additional_account(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            response=Response('https://search.example.org',200,'receipt',{},'2026-01-01','ok')
            url='https://aeroleads.com/in/consenting-adult'
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,[dict(url=url,title='Consenting Adult')]))):
                run_sync(engine.async_search('name',engine.root,'seed',0))
            self.assertEqual(engine.nodes,{})
            self.assertEqual(engine.evidence_pages[url]['kind'],'directory_mention')
