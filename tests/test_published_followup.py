import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.store import Store


class PublishedFollowupTests(unittest.TestCase):
    def test_document_already_read_in_the_same_provider_record_is_not_requested_again(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',root/'cache','offline')
            response=Response('https://provider.example.org',200,'read pages',{},'2026-11-15','ok')
            owner=engine.add('https://linkedin.com/in/publicalias',engine.root,'seed',response,'owned',0);owner.provided_seed=True
            target='https://lnkd.in/published'
            engine.evidence_pages[target]={'url':target,'kind':'provider_page_record'}
            with patch.object(engine,'read_public_page',AsyncMock()) as reader:
                run_sync(engine.async_follow_published_documents(owner,response,[dict(url=owner.url,links=[dict(url=target,quote='Read here')])],[]))
            reader.assert_not_awaited()

    def test_only_observed_document_link_is_read_and_upstream_receipt_is_retained(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',root/'cache','offline')
            response=Response('https://provider.example.org',200,'recorded post',{},'2026-11-15','ok')
            owner=engine.add('https://linkedin.com/in/publicalias',engine.root,'seed',response,'provided',0)
            owner.provided_seed=True
            parent='https://linkedin.com/posts/publicalias_article-123'
            target='https://lnkd.in/publishedOnly'
            records=[dict(url=parent,parent_url=None,text='My published article',links=[dict(url=target,quote='Read here: '+target),dict(url='https://github.com/unrelated',quote='A cited library')])]
            opened=[dict(url=target,parent_url=None,text='Short link response',links=[])]
            with patch.object(engine,'read_public_page',AsyncMock(return_value=(response,opened))) as reader:
                run_sync(engine.async_follow_published_documents(owner,response,records,['name']))
            reader.assert_awaited_once_with(target)
            reference=engine.evidence_pages[target]['published_references'][0]
            self.assertEqual(reference['parent'],parent)
            self.assertEqual(reference['source_hash'],response.body_hash)
            self.assertEqual(reference['quote'],'Read here: '+target)
            self.assertNotIn('https://github.com/unrelated',engine.nodes)

    def test_unanchored_source_does_not_authorize_document_expansion(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',root/'cache','offline')
            response=Response('https://provider.example.org',200,'record',{},'2026-11-15','ok')
            owner=engine.add('https://linkedin.com/in/publicalias',engine.root,'seed',response,'name only',0)
            with patch.object(engine,'read_public_page',AsyncMock()) as reader:
                run_sync(engine.async_follow_published_documents(owner,response,[dict(url=owner.url,links=[dict(url='https://lnkd.in/published',quote='Read here')])],[]))
            reader.assert_not_awaited()

    def test_article_byline_supports_only_an_already_observed_matching_profile(self):
        for observed in (True,False):
            with self.subTest(observed=observed), tempfile.TemporaryDirectory() as directory:
                root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
                engine=Engine(store,'self',root/'cache','offline')
                response=Response('https://provider.example.org',200,'recorded pages',{},'2026-11-15','ok')
                owner=engine.add('https://linkedin.com/in/publicalias',engine.root,'seed',response,'owned seed',0);owner.provided_seed=True
                profile='https://medium.com/@differentAlias'
                if observed: engine.add(profile,engine.root,'seed',response,'observed search lead',0)
                article=profile+'/published-article'
                records=[dict(url=owner.url,text='Published blog',parent_url=None,links=[dict(url=article,quote='Read my article: '+article)])]
                opened=[dict(url=article,text='# Article title\n\nConsenting Adult\n\nJan 31, 2026\n\nBody',parent_url=None,links=[])]
                with patch.object(engine,'read_public_page',AsyncMock(return_value=(response,opened))):
                    run_sync(engine.async_follow_published_documents(owner,response,records,[]))
                if observed:
                    node=engine.nodes[profile]
                    self.assertEqual(node.name,'Consenting Adult')
                    self.assertTrue(any(e.mechanism=='crosslink' and not e.hard and 'Article title' in e.quote for e in node.evidence))
                else: self.assertNotIn(profile,engine.nodes)
