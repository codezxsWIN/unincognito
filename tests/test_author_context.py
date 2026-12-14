import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.providers import Page
from unincognito.store import Store

class AuthorContextTests(unittest.TestCase):
    def setup_engine(self,directory):
        root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{'college':'Example College'},True,True)
        engine=Engine(store,'self',root/'cache','offline')
        response=Response('https://api.groq.com',200,'recorded response',{},'2026-01-01','ok')
        node=engine.add('https://www.linkedin.com/in/public-alias',engine.root,'seed',response,'Consenting Adult',0)
        return engine,response,node

    def test_header_context_is_sourced_soft_and_survives_later_blocked_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,r,node=self.setup_engine(directory)
            record=dict(url='https://www.linkedin.com/posts/public-alias_blog-123',text='Title\n**Consenting Adult**: Student at Example College\n---\nA post about somebody else')
            engine.record_post_author_context(node,r,record)
            evidence=next(e for e in node.evidence if e.mechanism=='context')
            self.assertFalse(evidence.hard);self.assertEqual(evidence.group,node.url)
            self.assertIn('Example College',evidence.quote)
            blocked=Response(node.fetch_url,403,'blocked',{},'2026-01-01','blocked')
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=Page(node.fetch_url,blocked))):
                run_sync(engine.async_inspect(node))
            self.assertEqual(node.state,'unknown')
            self.assertEqual(node.name,'Consenting Adult')
            self.assertEqual(node.facts[0]['field'],'college')
            self.assertEqual(node.facts[0]['source_url'],record['url'])

    def test_body_mentions_wrong_author_or_wrong_slug_do_not_bind_context(self):
        samples=[('public-alias','**Another Person**: Example College\n---\nConsenting Adult'),
                 ('public-alias','**Consenting Adult**: An author\n---\nA friend studies at Example College'),
                 ('different-alias','**Consenting Adult**: Example College')]
        for slug,text in samples:
            with self.subTest(slug=slug,text=text),tempfile.TemporaryDirectory() as directory:
                engine,r,node=self.setup_engine(directory)
                engine.record_post_author_context(node,r,dict(url='https://linkedin.com/posts/'+slug+'_post-123',text=text))
                self.assertFalse(any(e.mechanism=='context' for e in node.evidence))
                self.assertEqual(node.facts,[])
