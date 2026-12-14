"""Full fetched context must not silently replace an operator review decision."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

from unincognito.engine import Engine
from unincognito.net import Response,search_url
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'


class ReviewMetadataGateTests(unittest.TestCase):
    def prepare(self,directory):
        root=Path(directory);store=Store(root/'db')
        store.enroll_digest('s','Synthetic Person',{'occupation':'Student','city':'Example'},'a'*64,
            'synthetic unit test',True,STAMP,synthetic=True,seed_profiles=['https://github.com/anchor'])
        engine=Engine(store,'s',root/'cache','offline',use_prior_hints=False)
        source=Response('https://api.github.com/users/anchor',200,'Provided profile',{},STAMP,'ok')
        owner=engine.add('https://github.com/anchor',engine.root,'seed',source,'Provided profile',0)
        owner.provided_seed=True;owner.state='ok';owner.expanded=True
        engine.queue.clear();engine.queued.clear()
        search=Response(search_url('"Synthetic Person"'),200,'Search proposal',{},STAMP,'ok')
        child=engine.add('https://github.com/proposed-alias',engine.root,'seed',search,'Synthetic Person',1,
                         observation_type='search_provider_record')
        child.operator_decision='needs_review'
        body=dict(login='proposed-alias',type='User',name='Synthetic Person',bio='Student in Example',
                  company=None,location='Example',blog='')
        profile=Response('https://api.github.com/users/proposed-alias',200,json.dumps(body),{},STAMP,'ok')
        engine.net.put(profile)
        return engine,owner,child,profile

    def test_matching_fetched_context_does_not_approve_or_expand_a_review_proposal(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,_,child,profile=self.prepare(directory)
            with patch.object(engine,'async_expand',AsyncMock(side_effect=AssertionError('unapproved expansion'))) as expand:
                asyncio.run(engine.async_process_queue(defer_handle_probes=True))
            expand.assert_not_awaited()
            self.assertEqual(child.namesake_status,'context_match')
            self.assertEqual(child.operator_decision,'needs_review')
            self.assertIn(child.url,engine.queued)
            self.assertTrue(any(entry[2]==child.url for entry in engine.queue))
            self.assertEqual(sum(entry[2]==child.url for entry in engine.queue),1)
            self.assertFalse(engine.anchored_reader_path(child))
            self.assertFalse(any('wall-clock budget' in note for note in engine.notes))
            self.assertTrue(any(event['url']==profile.url and event['state']=='ok' for event in engine.net.events))
            self.assertEqual(engine.net.http_attempts,[])

    def test_fetched_published_ownership_claim_can_resolve_a_previous_search_proposal(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,child,_=self.prepare(directory)
            quote=json.dumps({'provider':'github','url':child.url})
            source=Response('https://person.example/about',200,quote,{},STAMP,'ok')
            engine.add(child.url,owner.url,'crosslink',source,quote,1,hard=True,
                       connection={'relation':'published_ownership_claim'})
            async def finish_expansion(node,page,**options):node.expanded=True
            with patch.object(engine,'async_expand',AsyncMock(side_effect=finish_expansion)) as expand:
                asyncio.run(engine.async_process_queue(defer_handle_probes=True))
            expand.assert_awaited_once()
            self.assertTrue(expand.await_args.kwargs['defer_handle_probes'])
            self.assertEqual(child.namesake_status,'self_declared_link')
            self.assertEqual(child.operator_decision,'')

    def test_pending_review_blocks_direct_handle_probes_and_wave_fanout(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,child,_=self.prepare(directory);engine.handles.add(owner.handle)
            with patch.object(engine.providers,'async_profile',AsyncMock(side_effect=AssertionError('unapproved profile probe'))), \
                 patch.object(engine.providers,'async_search',AsyncMock(side_effect=AssertionError('unapproved search'))):
                asyncio.run(engine.async_probe_handle(child))
            self.assertTrue(engine.platform_probes)
            self.assertTrue(all(row['state']=='unattempted' and not row['requested'] for row in engine.platform_probes))
            # The wave may fetch the proposed profile for its context check,
            # but must not expand its handles or links before review.
            asyncio.run(engine.async_handle_waves())
            self.assertEqual(child.operator_decision,'needs_review')
            self.assertFalse(child.expanded)
            self.assertFalse(any(row.get('requested') for row in engine.platform_probes))
            self.assertEqual(engine.net.http_attempts,[])

    def test_bare_email_identifier_anchor_does_not_require_profile_review_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.enroll_digest('email','published.alias@example.org',{'seed_email':'published.alias@example.org'},
                'b'*64,'synthetic unit test',True,STAMP,synthetic=True)
            result=Engine(store,'email',root/'cache','offline',scan_profile='quick').run()
            self.assertEqual(result['requests'],0);self.assertEqual(result['http_attempts'],[])
            # The deliberately empty corpus is an explicit replay error,
            # rather than an AttributeError or a false "no accounts" result.
            self.assertEqual(result['state'],'error')
            self.assertTrue(any('Offline receipt missing' in event['note'] for event in result['events']))
