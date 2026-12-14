import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from unincognito.engine import Engine
from unincognito.net import Response, run_sync
from unincognito.public_reader import page_records, reader_payload
from unincognito.store import Store

SOURCE = 'https://www.linkedin.com/posts/public-alias_blog-activity-123'
SHORT = 'https://lnkd.in/example'
ARTICLE = 'https://medium.com/@differentAlias/article-123'


def opened(url, content):
    return dict(type='browser.open', name='browser.open', arguments=json.dumps({'id': url}),
                search_results={'results': [dict(url=url, content=content)]})


def response(tools):
    return Response('https://api.groq.com/openai/v1/chat/completions', 200,
                    json.dumps({'choices': [{'message': {'content': 'Invented https://x.com/fake',
                                                       'executed_tools': tools}}]}), {}, '2026-01-01', 'ok')


class PublicReaderTests(unittest.TestCase):
    def test_mixed_open_results_preserve_provider_status_and_denied_receipt(self):
        media='https://media.example.org/image.png'
        r=response([opened(SOURCE,'Published article with image: '+media),
                    opened(media,'\nURL:\n'+media+'\n```\nYou do not have access to this site.\n```')])
        records=page_records(r,SOURCE)
        self.assertEqual([p['state'] for p in records],['ok','blocked'])
        self.assertEqual(records[1]['parent_url'],SOURCE)
        self.assertEqual(records[1]['links'],[])
        self.assertIn('You do not have access',records[1]['text'])
        self.assertEqual((r.status,r.state),(200,'ok'))

    def test_article_discussing_access_failure_is_not_an_error_page(self):
        for text in ('# Debugging access denied\nThis article explains permissions.',
                     'You do not have access to this site.\nHere is why this message appears.',
                     'A quote: "You do not have access to this site."'):
            with self.subTest(text=text):
                self.assertEqual(page_records(response([opened(SOURCE,text)]),SOURCE)[0]['state'],'ok')

    def test_later_denial_preserves_earlier_page_and_index_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            index=response([]);owner=engine.add('https://linkedin.com/in/public-alias',engine.root,'seed',index,'seed',0)
            engine.record_indexed_page({'url':SOURCE,'title':'An indexed article'},'query',index,engine.root)
            good=response([opened(SOURCE,'A readable article')])
            engine.consume_public_records(owner,good,page_records(good,SOURCE),['query'])
            engine.evidence_pages[SOURCE]['published_references']=[{'parent':'https://example.org/original'}]
            denial=response([opened(SOURCE,'You do not have access to this site.')])
            engine.consume_public_records(owner,denial,page_records(denial,SOURCE),['later'])
            page=engine.evidence_pages[SOURCE]
            self.assertEqual(page['kind'],'provider_access_error')
            self.assertEqual(page['previous_observations'][0]['source_hash'],good.body_hash)
            self.assertEqual(page['previous_observations'][0]['quote'],'A readable article')
            self.assertEqual(page['indexed_observations'][0]['source_hash'],index.body_hash)
            self.assertEqual(page['published_references'][0]['parent'],'https://example.org/original')

    def test_denied_record_is_auditable_but_cannot_add_identity_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{'college':'Example College'},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            r=response([opened(SOURCE,'You do not have access to this site.')])
            owner=engine.add('https://linkedin.com/in/public-alias',engine.root,'seed',r,'provided',0)
            owner.provided_seed=True
            records=page_records(r,SOURCE)
            engine.consume_public_records(owner,r,records,['query'])
            retained=engine.evidence_pages[SOURCE]
            self.assertEqual(retained['kind'],'provider_access_error')
            self.assertFalse(retained['content_available'])
            self.assertEqual(retained['source_hash'],r.body_hash)
            self.assertEqual(retained['published_links'],[])
            # Even a malformed upstream record containing biography-like text
            # cannot bypass a recorded blocked state in a downstream consumer.
            records[0]['text']='**Consenting Adult**: Example College'
            records[0]['links']=[{'url':'https://github.com/unrelated','quote':'My GitHub'}]
            engine.record_post_author_context(owner,r,records[0])
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(r,records))):
                run_sync(engine.async_read_profile_evidence(owner))
            self.assertEqual(len(owner.evidence),1)
            self.assertEqual(owner.facts,[])
            self.assertNotIn('https://github.com/unrelated',engine.nodes)
            engine.record_indexed_page({'url':SOURCE,'title':'Later indexed result'},'later',r,engine.root)
            self.assertEqual(engine.evidence_pages[SOURCE]['kind'],'provider_access_error')
            self.assertEqual(engine.evidence_pages[SOURCE]['reader_state'],'blocked')

    def test_only_executed_url_bound_chain_is_retained(self):
        r = response([opened(SOURCE, 'L0: URL: ' + SOURCE + '\nL1: Read here: ' + SHORT),
                      opened(SHORT, 'L0: Destination: ' + ARTICLE),
                      opened(ARTICLE, 'L0: An article\nL1: Consenting Adult'),
                      opened('https://x.com/fake', 'unrelated')])
        records = page_records(r, SOURCE)
        self.assertEqual([x['url'] for x in records], [SOURCE, SHORT, ARTICLE])
        self.assertEqual(records[1]['parent_url'], SOURCE)
        self.assertEqual(records[2]['parent_url'], SHORT)

    def test_comment_links_model_prose_and_mismatched_results_are_ignored(self):
        r = response([opened(SOURCE, 'L0: Blog\nL1: ## Comments\nL2: ' + ARTICLE), opened(ARTICLE, 'guessed')])
        self.assertEqual(len(page_records(r, SOURCE)), 1)
        self.assertEqual(page_records(r, SOURCE)[0]['links'], [])
        broken = opened(SOURCE, 'body')
        broken['search_results']['results'][0]['url'] = ARTICLE
        self.assertEqual(page_records(response([broken]), SOURCE), [])
        self.assertEqual(page_records(response([]), SOURCE), [])
        with self.assertRaises(ValueError):
            reader_payload('http://127.0.0.1/secret')

    def test_automatic_post_reader_adds_sourced_soft_crosslink(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'db')
            store.confirm('self', 'Consenting Adult', {}, True, True)
            engine = Engine(store, 'self', Path(directory) / 'cache', 'offline')
            r = response([opened(SOURCE, 'Read here: ' + SHORT), opened(SHORT, ARTICLE), opened(ARTICLE, '# Article\n\nConsenting Adult\n\nJan 1, 2026')])
            owner = engine.add('https://linkedin.com/in/public-alias', engine.root, 'seed', r, 'name search', 0)
            engine.add('https://medium.com/@differentAlias',engine.root,'seed',r,'observed profile result',0)
            engine.record_indexed_page(dict(url=SOURCE, title='Consenting Adult blog'), 'name', r, engine.root)
            with patch.object(engine.providers, 'async_read_public_page', AsyncMock(return_value=(r, page_records(r, SOURCE)))):
                run_sync(engine.async_read_evidence_pages())
            target = engine.nodes['https://medium.com/@differentAlias']
            edge = next(e for e in target.evidence if e.mechanism=='crosslink')
            self.assertEqual(edge.parent, owner.url)
            self.assertEqual(edge.source_url, SHORT)
            self.assertFalse(edge.hard)
            self.assertEqual(edge.observation_type,'provider_rendered_page')
            self.assertEqual(edge.source_hash, r.body_hash)
            self.assertIn(SOURCE, edge.detail)
            self.assertIn(ARTICLE, edge.quote)
            self.assertEqual(target.facts[0]['quote_format'],'rendered article byline')
            self.assertEqual(target.name,'Consenting Adult')

    def test_cycles_duplicates_and_navigation_do_not_expand(self):
        r=response([opened(SOURCE,'Read: '+SHORT),opened(SHORT,'Back '+SOURCE+'\n## Navigation\n'+ARTICLE),opened(SOURCE,'duplicate'),opened(ARTICLE,'unrelated')])
        records=page_records(r,SOURCE)
        self.assertEqual([x['url'] for x in records],[SOURCE,SHORT])
        self.assertIsNone(records[0]['parent_url'])
        self.assertEqual(records[1]['parent_url'],SOURCE)

    def test_mentioned_person_is_not_added_as_subject_account(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            other='https://linkedin.com/in/another-person'
            r=response([opened(SOURCE,'Thanks to our mentor '+other),opened(other,'Another Person')])
            engine.add('https://linkedin.com/in/public-alias',engine.root,'seed',r,'search',0)
            engine.record_indexed_page(dict(url=SOURCE,title='Consenting Adult'), 'name',r,engine.root)
            with patch.object(engine.providers,'async_read_public_page',AsyncMock(return_value=(r,page_records(r,SOURCE)))):
                run_sync(engine.async_read_evidence_pages())
            self.assertNotIn(other,engine.nodes)
            self.assertIn(other,engine.evidence_pages)

    def test_reported_host_alias_is_preserved_without_path_rewriting(self):
        requested='http://example.org/profile?tab=links'
        returned='https://www.example.org/profile?tab=links'
        tool=opened(requested,'My GitHub: https://github.com/changedAlias')
        tool['search_results']['results'][0]['url']=returned
        records=page_records(response([tool]),requested)
        self.assertEqual(records[0]['url'],returned)
        self.assertEqual(records[0]['requested_url'],requested)
        tool['search_results']['results'][0]['url']='https://www.example.org/other-profile'
        self.assertEqual(page_records(response([tool]),requested),[])

    def test_byline_is_not_a_name_mention_in_article_prose(self):
        from unincognito.public_reader import medium_byline
        self.assertIsNone(medium_byline('# Article\n\nAnother Author\n\nAn essay mentions Consenting Adult.'))
        self.assertEqual(medium_byline('# Article\n\nAnother Author\n\nJan 1, 2026')['name'],'Another Author')
