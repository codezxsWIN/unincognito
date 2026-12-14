"""Synthetic provider renderings test linkage, not live identity claims."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch

from unincognito.engine import Engine
from unincognito.net import Response,run_sync
from unincognito.public_reader import page_records
from unincognito.providers import Page
from unincognito.self_declaration import labelled_platform
from unincognito.store import Store

POST='https://www.linkedin.com/posts/owned-alias_article-123'
SHORT='https://lnkd.in/example'
PROFILE='https://medium.com/@synthetic-author'


def response(parent_text, child_text):
    def opened(url,text):
        return {'type':'browser.open','name':'browser.open',
                'arguments':json.dumps({'id':url}),
                'search_results':{'results':[{'url':url,'content':text}]}}
    body=json.dumps({'choices':[{'message':{'executed_tools':[opened(POST,parent_text),opened(SHORT,child_text)]}}]})
    return Response('https://api.groq.com/openai/v1/chat/completions#request-sha256=synthetic',
                    200,body,{},'2026-01-01T00:00:00Z','ok')


class LabelledShortlinkTests(unittest.TestCase):
    def setup_case(self,directory,anchor=True,existing=False):
        root=Path(directory);store=Store(root/'db');store.confirm('self','Synthetic Adult',{},True,True)
        engine=Engine(store,'self',root/'cache','offline')
        r=response('My Medium: '+SHORT,'Because this is an external link, we’re unable to verify it for safety.\n'+PROFILE)
        owner=engine.add('https://linkedin.com/in/owned-alias',engine.root,'seed',r,'anchor',0)
        owner.provided_seed=anchor
        if existing:
            candidate=engine.add(PROFILE,engine.root,'seed',r,'Search proposal',0)
            candidate.operator_decision='needs_review'
        return engine,owner,r

    def test_labelled_two_record_chain_adds_soft_receipt_and_preserves_review(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,owner,r=self.setup_case(folder,existing=True)
            records=page_records(r,POST)
            engine.record_labelled_reference_chains(owner,r,records)
            node=engine.nodes[PROFILE]
            self.assertEqual(node.operator_decision,'needs_review')
            edge=next(e for e in node.evidence if e.mechanism=='crosslink')
            self.assertEqual(edge.parent,owner.url)
            self.assertEqual(edge.source_hash,r.body_hash)
            self.assertEqual(edge.observation_type,'provider_rendered_page')
            self.assertFalse(edge.hard)
            for value in ('My Medium',SHORT,PROFILE):self.assertIn(value,edge.quote)
            self.assertIn('interstitial',edge.detail.lower())
            self.assertIn('not',edge.detail.lower())
            self.assertIn('redirect',edge.detail.lower())

    def test_new_observed_destination_is_added_with_sourced_soft_edge(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,owner,r=self.setup_case(folder)
            engine.record_labelled_reference_chains(owner,r,page_records(r,POST))
            node=engine.nodes[PROFILE]
            self.assertTrue(any(e.mechanism=='crosslink' and not e.hard and e.source_hash==r.body_hash for e in node.evidence))

    def test_separate_reader_responses_keep_each_quote_bound_to_its_own_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,owner,r=self.setup_case(folder)
            tools=json.loads(r.body)['choices'][0]['message']['executed_tools']
            def separate(tool,label):
                return Response(r.url+'-'+label,200,json.dumps({'choices':[{'message':{'executed_tools':[tool]}}]}),{},r.fetched_at,'ok')
            upstream=separate(tools[0],'upstream');downstream=separate(tools[1],'downstream')
            parent=page_records(upstream,POST)[0];child=page_records(downstream,SHORT)[0]
            with patch.object(engine,'read_public_page',AsyncMock(return_value=(downstream,[child]))):
                run_sync(engine.async_follow_published_documents(owner,upstream,[parent],[]))
            edge=next(e for e in engine.nodes[PROFILE].evidence if e.mechanism=='crosslink')
            self.assertEqual(edge.quote,'My Medium: '+SHORT)
            self.assertEqual(edge.source_url,POST);self.assertEqual(edge.source_hash,upstream.body_hash)
            self.assertEqual(edge.connection['source_url'],SHORT)
            self.assertEqual(edge.connection['source_hash'],downstream.body_hash)
            self.assertEqual(edge.connection['quote'],PROFILE)
            self.assertNotEqual(edge.source_hash,edge.connection['source_hash'])
            self.assertFalse(edge.hard)
            self.assertIn('not an HTTP redirect',edge.connection['interpretation'])

    def test_labelled_claim_gets_fetch_tier_and_expands_an_alias_without_context_words(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,owner,r=self.setup_case(folder)
            engine.record_labelled_reference_chains(owner,r,page_records(r,POST))
            child=engine.nodes[PROFILE]
            edge=next(e for e in child.evidence if e.mechanism=='crosslink')
            self.assertEqual(edge.strength_tier,'self_declaration_plus_handle_match')
            self.assertFalse(edge.hard)
            destination=Response(PROFILE,200,'An anonymous author profile',{},r.fetched_at,'ok')
            self.assertTrue(run_sync(engine.async_context_gate(child,Page(PROFILE,destination,name='Anonymous'))))
            self.assertEqual(child.namesake_status,'self_declared_link')
            self.assertEqual(edge.strength_tier,'self_declaration_plus_fetch_confirmation')
            self.assertTrue(edge.hard)
            self.assertEqual(child.facts[0]['quote'],'My Medium: '+SHORT)
            self.assertEqual(child.facts[0]['declared_handle'],'synthetic-author')
            self.assertIn(destination.body_hash,edge.detail)

    def test_blocked_or_unconfirmed_destination_does_not_upgrade_the_claim(self):
        for state,confirmed in [('blocked',True),('ok',False)]:
            with self.subTest(state=state),tempfile.TemporaryDirectory() as folder:
                engine,owner,r=self.setup_case(folder)
                engine.record_labelled_reference_chains(owner,r,page_records(r,POST));child=engine.nodes[PROFILE]
                response=Response(PROFILE,403 if state=='blocked' else 200,'',{},r.fetched_at,state)
                self.assertFalse(run_sync(engine.async_context_gate(child,Page(PROFILE,response,raw={'profile_fetch_confirmed':confirmed}))))
                self.assertFalse(child.evidence[0].hard)

    def test_foreign_author_and_quoted_third_party_claim_do_not_link(self):
        for foreign,quotation in [(True,'My Medium: '+SHORT),(False,'Someone wrote: My Medium: '+SHORT)]:
            with self.subTest(foreign=foreign),tempfile.TemporaryDirectory() as folder:
                engine,owner,r=self.setup_case(folder)
                records=page_records(response(quotation,'Because this is an external link, we’re unable to verify it for safety.\n'+PROFILE),POST)
                if foreign:
                    records[0]['url']=POST.replace('owned-alias','another-author');records[1]['parent_url']=records[0]['url']
                engine.record_labelled_reference_chains(owner,r,records)
                self.assertNotIn(PROFILE,engine.nodes)

    def test_account_labels_use_registry_names(self):
        self.assertEqual(labelled_platform('My Dev.to account: https://lnkd.in/example'),'devto')
        self.assertEqual(labelled_platform('My Hacker News: https://lnkd.in/example'),'hackernews')
        self.assertIsNone(labelled_platform('Someone said My Medium: https://lnkd.in/example'))

    def test_unanchored_unlabelled_ambiguous_blocked_and_wrong_platform_do_not_link(self):
        for case in ('unanchored','unlabelled','ambiguous','blocked','mismatched','unrelated_warning'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as folder:
                engine,owner,_=self.setup_case(folder,anchor=case!='unanchored')
                parent=('Read here: ' if case=='unlabelled' else 'My GitHub: ' if case=='mismatched' else 'My Medium: ')+SHORT
                child='You do not have access to this site.' if case=='blocked' else 'Because this is an external link, we’re unable to verify it for safety.\n'+PROFILE
                if case=='unrelated_warning':child='Unrelated warning about a different site.\n'+PROFILE
                if case=='ambiguous':child+='\nhttps://medium.com/@other-author'
                r=response(parent,child)
                engine.record_labelled_reference_chains(owner,r,page_records(r,POST))
                self.assertNotIn(PROFILE,engine.nodes)

    def test_missing_interstitial_and_unrelated_returned_record_do_not_link(self):
        with tempfile.TemporaryDirectory() as folder:
            engine,owner,r=self.setup_case(folder)
            records=page_records(r,POST)
            engine.record_labelled_reference_chains(owner,r,records[:1])
            self.assertNotIn(PROFILE,engine.nodes)
            records[1]['parent_url']='https://example.org/unrelated'
            engine.record_labelled_reference_chains(owner,r,records)
            self.assertNotIn(PROFILE,engine.nodes)
