import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.providers import Page
from unincognito.store import Store
from unincognito.model import identity,canonical

class ObservedUrlTests(unittest.TestCase):
    def test_connection_display_destination_preserves_the_published_url(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            source='https://www.github.com/SourceAlias'
            receipt=Response('https://api.github.com/users/sourcealias/social_accounts',200,'social fields',{},'2026-01-01','ok')
            node=engine.add(source,engine.root,'seed',receipt,'provided source',0)
            target='https://www.linkedin.com/in/Public-Alias/?ref=profile'
            engine.add_page_links(node,Page(source,receipt,links=[(target,'Published social field',True)]))
            connection=next(iter(engine.connections.values()))
            self.assertEqual(connection['target_url'],target)
            self.assertEqual(connection['source_account_url'],source)
            self.assertEqual(connection['account_id'],canonical(target))
            self.assertEqual(engine.nodes[canonical(target)].fetch_url,target)

    def test_fetch_preserves_scheme_www_case_and_query(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            original='http://www.example.org/Profile/Name?language=en'
            receipt=Response('https://search.example.org',200,'result',{},'2026-01-01','ok')
            node=engine.add(original,engine.root,'seed',receipt,'observed result',0)
            self.assertEqual(node.url,original)
            self.assertEqual(node.observed_urls,[original])
            self.assertEqual(node.fetch_url,original)
            page=Page(original,receipt,name='Consenting Adult')
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=page)) as fetch:
                run_sync(engine.async_inspect(node))
            fetch.assert_awaited_once_with(original)

    def test_guessed_probe_is_not_published_url_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            receipt=Response('https://api.example.org',403,'blocked',{},'2026-01-01','blocked')
            node=engine.add('https://x.com/guessedAlias',engine.root,'handle',receipt,'attempted probe',1)
            self.assertEqual(node.observed_urls,[])
            self.assertEqual(node.probe_urls,['https://x.com/guessedAlias'])
            observed='https://www.x.com/guessedAlias?source=published'
            engine.add(observed,engine.root,'crosslink',receipt,'published link',1)
            self.assertEqual(node.fetch_url,observed)
            self.assertEqual(node.observed_urls,[observed])

    def test_stackoverflow_profile_route_is_not_fabricated_from_name(self):
        self.assertEqual(identity('https://stackoverflow.com/users/12345/name'),('stackoverflow','12345'))
        self.assertEqual(canonical('https://stackoverflow.com/users/12345/name'),'https://stackoverflow.com/users/12345')
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            r=Response('https://search.example.org',200,'result',{},'2026-01-01','ok')
            url='https://stackoverflow.com/users/consenting-adult'
            self.assertTrue(engine.record_indexed_page(dict(url=url,title='Consenting Adult'),'name',r,engine.root))
            self.assertEqual(engine.evidence_pages[url]['kind'],'unresolved_profile_url')
            self.assertIsNone(engine.add(url,engine.root,'seed',r,'name',0))

    def test_unknown_web_resource_keys_preserve_meaningful_distinctions(self):
        pairs=[('https://example.org/profile?id=alice','https://example.org/profile?id=bob'),
               ('https://example.org/a%2Fb','https://example.org/a/b'),
               ('http://example.org/profile','https://example.org/profile'),
               ('https://www.example.org/profile','https://example.org/profile'),
               ('https://example.org/#/alice','https://example.org/#/bob'),
               ('https://example.org/profile/','https://example.org/profile')]
        for first,second in pairs:
            with self.subTest(first=first,second=second):self.assertNotEqual(canonical(first),canonical(second))
        self.assertEqual(canonical('https://example.org/#bio'),'https://example.org')

    def test_intake_preserves_original_profile_address(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db')
            url='http://www.youtube.com/@OriginalAlias/about?view=public'
            record=store.confirm('self','Consenting Adult',{},True,True,seed_profiles=[url])
            self.assertEqual(record['seed_profiles'],[url])
            with self.assertRaises(ValueError):store.confirm('bad','Consenting Adult',{},True,True,seed_profiles=[None])

    def test_medium_article_is_a_document_even_when_linked_from_profile(self):
        from unincognito.providers import Page
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            r=Response('https://api.github.com/users/source',200,'profile',{},'2026-01-01','ok')
            node=engine.add('https://github.com/source',engine.root,'seed',r,'seed',0)
            article='https://medium.com/@author/a-published-article'
            self.assertEqual(identity(article)[0],'web')
            self.assertEqual(canonical(article),article)
            self.assertIsNone(engine.add(article,node.url,'crosslink',r,'My article',1))
            engine.add_page_links(node,Page(node.fetch_url,r,links=[(article,'My article',True)]))
            self.assertNotIn('https://medium.com/@author',engine.nodes)
            self.assertEqual(engine.evidence_pages[article]['kind'],'published_document_link')
            self.assertEqual(engine.evidence_pages[article]['published_references'][0]['source_hash'],r.body_hash)
