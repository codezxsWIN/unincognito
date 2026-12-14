"""Real offline HTML/API parsers verify resource scope; no live identity claims."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'


class DocumentScopeTests(unittest.TestCase):
    def prepare(self,directory,seed='https://github.com/synthetic'):
        root=Path(directory);store=Store(root/'db')
        store.confirm('subject','Synthetic Person',{'occupation':'Student','city':'Example'},True,True,seed_profiles=[seed])
        engine=Engine(store,'subject',root/'cache','offline')
        response=Response(seed,200,'Operator-supplied focal profile',{},STAMP,'ok')
        node=engine.add(seed,engine.root,'seed',response,'Provided profile',0);node.provided_seed=True
        engine.pages[node.url]=Page(seed,response)
        return engine,node,response

    def cache_html(self,engine,url,body):
        response=Response(url,200,'<html><title>Public document</title>'+body+'</html>',{'content-type':'text/html'},STAMP,'ok')
        engine.net.put(response);return response

    def test_unowned_web_reference_is_a_document_and_is_fetched_once(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory);url='https://docs.example/guide'
            response=self.cache_html(engine,url,'<p>A project guide.</p><a href="https://github.com/unrelated">Contributor</a><a href="https://docs.example/next">Next chapter</a>')
            page=Page(owner.url,source,links=[(url,'Project documentation',False),(url,'Documentation again',False)])
            engine.add_page_links(owner,page)
            self.assertEqual(list(engine.nodes),[owner.url]);self.assertEqual(len(engine.document_queue),1)
            with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted HTTP')):
                asyncio.run(engine.async_process_documents());asyncio.run(engine.async_process_documents())
            self.assertEqual(sum(e['url']==url for e in engine.net.events),1)
            self.assertNotIn(url,engine.nodes)
            child=engine.nodes['https://github.com/unrelated']
            self.assertFalse(child.evidence[0].hard)
            self.assertEqual(child.evidence[0].type,'external_document_reference')
            document=engine.evidence_pages[url]
            self.assertEqual(document['source_hash'],response.body_hash)
            self.assertEqual(len(document['published_references']),2)
            self.assertEqual(len(document['published_links']),2)
            self.assertNotIn('https://docs.example/next',engine.document_queue)
            self.assertEqual(engine.net.http_attempts,[])

    def test_explicit_personal_site_field_remains_a_profile_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory);url='https://person.example/'
            engine.add_page_links(owner,Page(owner.url,source,links=[(url,'My website',True)]))
            self.assertIn('https://person.example',engine.nodes)
            self.assertFalse(engine.document_queue)

    def test_shared_context_from_an_external_reference_does_not_attribute_another_person(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory);url='https://docs.example/guide'
            self.cache_html(engine,url,'<a href="https://github.com/unrelated" rel="me">Our account</a>')
            engine.add_page_links(owner,Page(owner.url,source,links=[(url,'A reference',False)]))
            asyncio.run(engine.async_process_documents());child=engine.nodes['https://github.com/unrelated']
            body=json.dumps(dict(login='unrelated',type='User',name='Different Person',bio='Student in Example',company=None,location=None,blog=''))
            engine.net.put(Response('https://api.github.com/users/unrelated',200,body,{'content-type':'application/json'},STAMP,'ok'))
            profile=engine.providers.profile(child.url)
            self.assertFalse(asyncio.run(engine.async_context_gate(child,profile)))
            self.assertEqual(child.namesake_status,'excluded')
            check=next(f for f in child.facts if f.get('type')=='namesake_check')
            self.assertIn('student',check['tokens_found']);self.assertEqual(check['decision'],'excluded')
            self.assertIn('external document',child.namesake_reason.lower())

    def test_own_about_page_can_declare_an_anonymous_profile_without_a_name_shortcut(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory,'https://person.example/')
            url='https://person.example/about';target='https://github.com/independent-alias'
            self.cache_html(engine,url,'<a href="'+target+'">My GitHub</a>')
            engine.add_page_links(owner,Page(owner.url,source,links=[(url,'About me',False)]))
            asyncio.run(engine.async_process_documents());child=engine.nodes[target]
            body=json.dumps(dict(login='independent-alias',type='User',name='Anonymous',bio=None,company=None,location=None,blog=''))
            engine.net.put(Response('https://api.github.com/users/independent-alias',200,body,{'content-type':'application/json'},STAMP,'ok'))
            self.assertTrue(asyncio.run(engine.async_context_gate(child,engine.providers.profile(target))))
            self.assertEqual(child.namesake_status,'self_declared_link')
            self.assertEqual(child.evidence[0].strength_tier,'bio_link_plus_fetch_confirmation')
            self.assertEqual(child.evidence[0].source_url,url)

    def test_ordinary_profile_mentions_do_not_expand_on_shared_topic_context(self):
        for platform in ('github','mastodon'):
            with self.subTest(platform=platform),tempfile.TemporaryDirectory() as directory:
                engine,owner,source=self.prepare(directory)
                target='https://github.com/study-group' if platform=='github' else 'https://mastodon.social/@study-group'
                engine.add_page_links(owner,Page(owner.url,source,links=[(target,'A group I follow',False)]))
                child=engine.nodes[target]
                if platform=='github':
                    data=dict(login='study-group',type='User',name='Example Student Group',bio='Student community in Example',company=None,location=None,blog='')
                    url='https://api.github.com/users/study-group'
                    engine.net.put(Response(url,200,json.dumps(data),{'content-type':'application/json'},STAMP,'ok'))
                    page=engine.providers.profile(target)
                else:
                    response=Response('https://mastodon.social/api/v1/accounts/lookup?acct=study-group',200,'Public student group',{},STAMP,'ok')
                    page=Page(target,response,name='Example Student Group',text='Student community in Example')
                self.assertFalse(asyncio.run(engine.async_context_gate(child,page)))
                self.assertEqual(child.namesake_status,'excluded')
                check=next(f for f in child.facts if f.get('type')=='namesake_check')
                self.assertIn('student',check['tokens_found'])
                self.assertEqual(check['decision'],'excluded')
                self.assertIn('unclaimed outbound link',child.namesake_reason)
                self.assertFalse(child.expanded)

    def test_ordinary_link_to_matching_person_still_allows_context_review(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory);target='https://github.com/independent-alias'
            engine.add_page_links(owner,Page(owner.url,source,links=[(target,'Public contributor',False)]))
            child=engine.nodes[target]
            data=dict(login='independent-alias',type='User',name='Synthetic Person',bio='Student in Example',company=None,location=None,blog='')
            engine.net.put(Response('https://api.github.com/users/independent-alias',200,json.dumps(data),{'content-type':'application/json'},STAMP,'ok'))
            self.assertTrue(asyncio.run(engine.async_context_gate(child,engine.providers.profile(target))))
            self.assertEqual(child.namesake_status,'context_match')
            self.assertIn('ownership remains unverified',child.namesake_reason)
            self.assertFalse(any(e.hard for e in child.evidence))

    def test_exhausted_budget_retains_the_unfetched_document_without_inflation(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory);url='https://docs.example/guide'
            engine.add_page_links(owner,Page(owner.url,source,links=[(url,'A reference',False)]))
            engine.net.used=engine.net.budget
            before=engine.net.budget;asyncio.run(engine.async_process_documents())
            entry=engine.document_queue[url]
            self.assertEqual(entry['state'],'budget_exhausted');self.assertEqual(engine.net.budget,before)
            self.assertEqual(engine.net.http_attempts,[]);self.assertFalse(engine.evidence_pages[url]['destination_fetched'])

    def test_owned_document_cycles_stop_at_the_document_wave_cap(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,owner,source=self.prepare(directory,'https://person.example/')
            urls=['https://person.example/about','https://person.example/contact','https://person.example/links','https://person.example/about?cycle=1']
            for current,next_url in zip(urls,urls[1:]):self.cache_html(engine,current,'<a href="'+next_url+'">Next</a>')
            engine.add_page_links(owner,Page(owner.url,source,links=[(urls[0],'About',False)]))
            asyncio.run(engine.async_process_documents())
            self.assertEqual(engine.document_queue[urls[-1]]['state'],'hop_limit')
            self.assertEqual(sum(e['url'] in urls for e in engine.net.events),3)
