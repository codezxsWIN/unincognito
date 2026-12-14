"""Synthetic orchestration regressions; cached reader parsing is real, not live acceptance."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.model import digest
from unincognito.providers import Page
from unincognito.public_reader import reader_payload
from unincognito.store import Store


class SearchSchedulingTests(unittest.TestCase):
    def prepare(self,directory):
        root=Path(directory);store=Store(root/'db')
        store.confirm('self','Synthetic Adult',{},True,True)
        engine=Engine(store,'self',root/'cache','offline')
        engine.providers.search_provider='groq'
        response=Response('https://example.org/owned',200,'Synthetic anchor',{},'2026-01-01T00:00:00Z','ok')
        owner=engine.add('https://linkedin.com/in/owned-alias',engine.root,'seed',response,'Synthetic anchor',0)
        owner.provided_seed=True;owner.expanded=True
        return engine,owner,response

    def cache_reader(self,engine,url,text):
        payload=json.dumps(reader_payload(url),sort_keys=True,separators=(',',':'))
        endpoint='https://api.groq.com/openai/v1/chat/completions#request-sha256='+digest(payload.encode())
        tool=dict(type='browser.open',name='browser.open',arguments=json.dumps({'id':url}),
                  search_results={'results':[dict(url=url,content=text)]})
        response=Response(endpoint,200,json.dumps({'choices':[{'message':{'executed_tools':[tool]}}]}),
                          {'content-type':'application/json'},'2026-01-01T00:00:00Z','ok',request_body=payload)
        engine.net.put(response)
        return response

    def test_late_seed_search_post_is_read_and_published_target_processed(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,search_response=self.prepare(directory)
            post='https://www.linkedin.com/posts/owned-alias_article-activity-123'
            target='https://github.com/published-alias'
            reader=self.cache_reader(engine,post,'My GitHub profile: '+target)
            inspected=[]
            async def late_search():
                engine.record_indexed_page(dict(url=post,title='Synthetic Adult article'),'synthetic query',search_response,owner.url)
            async def inspect(node):
                inspected.append(node.url);node.expanded=True
                return Page(node.url,search_response)
            # Stub only orchestration inputs/profile expansion; use the actual
            # cached HTTP reader, parser, attribution and queue implementation.
            with patch.object(engine,'async_seed',AsyncMock()),patch.object(engine,'async_seed_name_search',side_effect=late_search),patch.object(engine,'async_inspect',side_effect=inspect),patch.object(engine,'async_expand',AsyncMock()):
                run_sync(engine.async_run())
            self.assertIn(post,engine.reader_attempts)
            self.assertEqual(engine.evidence_pages[post]['kind'],'provider_page_record')
            self.assertEqual(inspected,[target])
            evidence=next(e for e in engine.nodes[target].evidence if e.mechanism=='crosslink')
            self.assertEqual(evidence.source_hash,reader.body_hash)
            self.assertEqual(evidence.observation_type,'provider_rendered_page')
            self.assertEqual(engine.net.http_attempts,[])
            self.assertTrue(engine.net.events[0]['cached'])

    def test_attempted_and_ineligible_posts_do_not_starve_later_eligible_post(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,response=self.prepare(directory)
            for suffix in ('old-1','old-2','old-3'):
                post='https://www.linkedin.com/posts/owned-alias_'+suffix
                engine.record_indexed_page(dict(url=post,title='Synthetic Adult article'),'query',response,owner.url)
                engine.reader_attempts.add(post)
            orphan='https://www.linkedin.com/posts/missing-owner_article-activity-1'
            engine.record_indexed_page(dict(url=orphan,title='Synthetic Adult article'),'query',response,owner.url)
            unanchored=engine.add('https://linkedin.com/in/unconfirmed-alias',engine.root,'seed',response,'Synthetic search result',0)
            unconfirmed_post='https://www.linkedin.com/posts/unconfirmed-alias_article-activity-2'
            engine.record_indexed_page(dict(url=unconfirmed_post,title='Synthetic Adult article'),'query',response,unanchored.url)
            eligible='https://www.linkedin.com/posts/owned-alias_article-activity-3'
            engine.record_indexed_page(dict(url=eligible,title='Synthetic Adult article'),'query',response,owner.url)
            self.cache_reader(engine,eligible,'Published article text without links')
            run_sync(engine.async_read_evidence_pages(limit=1,anchored_only=True))
            self.assertIn(eligible,engine.reader_attempts)
            self.assertNotIn(orphan,engine.reader_attempts)
            self.assertNotIn(unconfirmed_post,engine.reader_attempts)
            self.assertEqual(engine.evidence_pages[eligible]['kind'],'provider_page_record')
            self.assertEqual(len(engine.net.events),1)
            self.assertEqual(engine.net.http_attempts,[])

    def test_tail_queue_checks_context_before_expanding_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,response=self.prepare(directory)
            engine.subject['context']['occupation']='Student'
            anchored=engine.add('https://github.com/published-alias',owner.url,'crosslink',response,'Published own profile',1,hard=True)
            unanchored=engine.add('https://github.com/unconfirmed-alias',engine.root,'seed',response,'Synthetic name-search result',0)
            inspected=[]
            async def inspect(node):
                inspected.append(node.url)
                return Page(node.url,response,text='Student' if node.url==anchored.url else 'Doctor')
            with patch.object(engine,'async_inspect',side_effect=inspect),patch.object(engine,'async_expand',AsyncMock()) as expand:
                run_sync(engine.async_process_queue(anchored_only=True))
            self.assertEqual(inspected,[anchored.url,unanchored.url])
            expand.assert_awaited_once()
            self.assertIs(expand.await_args.args[0],anchored)
            self.assertFalse(unanchored.expanded)
            self.assertEqual(unanchored.namesake_status,'possible_namesake')
            self.assertEqual(engine.net.events,[])

    def test_late_pass_reads_remaining_budget_without_marking_unattempted_posts(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,search_response=self.prepare(directory)
            engine.reader_attempts.add('https://linkedin.com/in/owned-alias')
            posts=['https://www.linkedin.com/posts/owned-alias_topic-activity-'+str(i) for i in range(7)]
            for post in posts:self.cache_reader(engine,post,'Synthetic public post without outgoing links')
            async def late_search():
                for post in posts:engine.record_indexed_page(dict(url=post,title='Synthetic post'),'query',search_response,owner.url)
            with patch.object(engine,'async_seed',AsyncMock()),patch.object(engine,'async_seed_name_search',side_effect=late_search):
                run_sync(engine.async_run())
            self.assertEqual(len(engine.reader_attempts),6)
            self.assertEqual(sum(post in engine.reader_attempts for post in posts),5)
            self.assertEqual(sum(engine.evidence_pages[post]['kind']=='provider_page_record' for post in posts),5)
            for post in posts[5:]:
                self.assertEqual(engine.evidence_pages[post]['kind'],'indexed_post')
                self.assertNotIn('reader_state',engine.evidence_pages[post])
            self.assertEqual(len(engine.net.http_attempts),0)

    def test_pending_review_is_not_expanded_after_later_anchored_linkage(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,response=self.prepare(directory)
            candidate=engine.add('https://github.com/synthetic-candidate',engine.root,'seed',response,'Search lead',0)
            candidate.operator_decision='needs_review'
            engine.add(candidate.url,owner.url,'crosslink',response,'My GitHub',1,hard=False,observation_type='provider_rendered_page')
            self.assertTrue(engine.anchored_reader_path(candidate))
            with patch.object(engine,'async_inspect',AsyncMock(return_value=Page(candidate.url,response,text='Search lead'))) as inspect,patch.object(engine,'async_expand',AsyncMock()) as expand:
                run_sync(engine.async_process_queue(anchored_only=True))
            inspect.assert_awaited_once();expand.assert_not_awaited()
            self.assertFalse(candidate.expanded)
            self.assertEqual(candidate.operator_decision,'needs_review')
            self.assertEqual(candidate.namesake_status,'context_unavailable')
            self.assertTrue(any(e.mechanism=='crosslink' for e in candidate.evidence))

    def test_primary_evidence_read_precedes_optional_context_searches(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('self','Consenting Adult',{'college':'Example College','city':'Example City'},True,True)
            engine=Engine(store,'self',root/'cache','offline')
            calls=[]
            async def search(query,*args): calls.append(('search',query))
            async def read(limit=3): calls.append(('read',limit))
            with patch.object(engine.providers,'async_discover',AsyncMock(return_value=[])),patch.object(engine,'async_search',side_effect=search),patch.object(engine,'async_read_evidence_pages',side_effect=read):
                run_sync(engine.async_seed())
            self.assertEqual(calls[0],('search','"Consenting Adult"'))
            self.assertEqual(calls[1],('read',1))
            self.assertEqual([c[0] for c in calls],['search','read','search','search'])

    def test_later_evidence_pass_does_not_overwrite_an_attempted_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',root/'cache','offline')
            url='https://www.linkedin.com/posts/publicalias_activity-123'
            engine.evidence_pages[url]={'url':url,'kind':'indexed_post','quote':'A published article','reader_state':'public_provider_record'}
            engine.reader_attempts.add(url)
            run_sync(engine.async_read_evidence_pages())
            self.assertEqual(engine.evidence_pages[url]['reader_state'],'public_provider_record')

    def test_later_search_does_not_downgrade_read_page_to_index_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            engine=Engine(store,'self',root/'cache','offline')
            url='https://www.linkedin.com/posts/publicalias_activity-123'
            engine.evidence_pages[url]={'url':url,'kind':'provider_page_record','quote':'Actually read page',
                'source_hash':'original-page-hash','published_links':[{'url':'https://example.org'}],'queries':['name']}
            response=Response('https://search.example.org',200,'search response',{},'2026-11-15','ok')
            engine.record_indexed_page({'url':url,'title':'Later search title'},'context query',response,engine.root)
            retained=engine.evidence_pages[url]
            self.assertEqual(retained['kind'],'provider_page_record')
            self.assertEqual(retained['quote'],'Actually read page')
            self.assertEqual(retained['source_hash'],'original-page-hash')
            self.assertEqual(len(retained['published_links']),1)
            self.assertEqual(retained['indexed_observations'][0]['source_hash'],response.body_hash)

    def test_prior_crosslink_prioritizes_rediscovered_post_but_requires_new_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,search=self.prepare(directory)
            first='https://www.linkedin.com/posts/owned-alias_first-activity-1'
            linked='https://www.linkedin.com/posts/owned-alias_second-activity-2'
            target='https://github.com/freshly-observed'
            old_hash='a'*64
            old=dict(subject_id='self',consent_sha256=engine.subject['consent_sha256'],mode='offline',state='partial',
                evidence_pages=[dict(url=linked,parent=owner.url,kind='provider_page_record',reader_state='ok',
                    source_hash=old_hash,published_links=[{'url':target}])],
                graph=dict(edges=[dict(parent=owner.url,target=target,source_url=linked,source_hash=old_hash,
                    mechanism='crosslink',quote='Old published link',fetched_at='2026-01-01T00:00:00Z',
                    observation_type='provider_rendered_page')]))
            engine.store.save_run('prior','self',old)
            for post in (first,linked):
                engine.record_indexed_page(dict(url=post,title='Synthetic public update'),'query',search,owner.url)
            self.cache_reader(engine,first,'Nothing related to an account.')
            fresh=self.cache_reader(engine,linked,'My GitHub profile: '+target)
            run_sync(engine.async_read_evidence_pages(limit=1,anchored_only=True))
            self.assertEqual(engine.reader_attempts,{linked})
            self.assertEqual(engine.evidence_pages[first]['kind'],'indexed_post')
            self.assertEqual(engine.evidence_pages[linked]['source_hash'],fresh.body_hash)
            edge=next(e for e in engine.nodes[target].evidence if e.mechanism=='crosslink')
            self.assertEqual(edge.source_hash,fresh.body_hash)
            self.assertNotEqual(edge.source_hash,old_hash)

    def test_first_run_orders_current_search_posts_without_history(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,search=self.prepare(directory)
            first='https://www.linkedin.com/posts/owned-alias_first-activity-1'
            second='https://www.linkedin.com/posts/owned-alias_second-activity-2'
            for post in (first,second):
                engine.record_indexed_page(dict(url=post,title='Synthetic public update'),'query',search,owner.url)
                self.cache_reader(engine,post,'No public links')
            run_sync(engine.async_read_evidence_pages(limit=1,anchored_only=True))
            self.assertEqual(engine.reader_attempts,{first})
            self.assertEqual(engine._prior_linked_sources,set())
            self.assertEqual(engine.evidence_pages[second]['kind'],'indexed_post')

    def test_history_ranking_ignores_different_subject_consent_and_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,search=self.prepare(directory)
            engine.store.confirm('other','Other Adult',{},True,True)
            first='https://www.linkedin.com/posts/owned-alias_first-activity-1'
            second='https://www.linkedin.com/posts/owned-alias_second-activity-2'
            old_hash='b'*64
            def prior(subject,consent,mode):
                return dict(subject_id=subject,consent_sha256=consent,mode=mode,state='partial',
                    evidence_pages=[dict(url=second,parent=owner.url,kind='provider_page_record',reader_state='ok',
                        source_hash=old_hash,published_links=[{'url':'https://example.org'}])],
                    graph=dict(edges=[dict(parent=owner.url,target='https://example.org',source_url=second,source_hash=old_hash,
                        mechanism='crosslink',quote='Old link',fetched_at='2026-01-01T00:00:00Z',
                        observation_type='provider_rendered_page')]))
            engine.store.save_run('other','other',prior('other',engine.subject['consent_sha256'],'offline'))
            engine.store.save_run('stale','self',prior('self','different-consent','offline'))
            engine.store.save_run('mode','self',prior('self',engine.subject['consent_sha256'],'live'))
            for post in (first,second):
                engine.record_indexed_page(dict(url=post,title='Synthetic public update'),'query',search,owner.url)
                self.cache_reader(engine,post,'No public links')
            run_sync(engine.async_read_evidence_pages(limit=1,anchored_only=True))
            self.assertEqual(engine.reader_attempts,{first})
            self.assertEqual(engine.store.prior_linked_sources('self',engine.subject['consent_sha256'],'offline'),set())
