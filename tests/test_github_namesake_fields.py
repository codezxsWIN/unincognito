import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store


class GitHubNamesakeFieldsTests(unittest.TestCase):
    def engine(self, directory):
        root=Path(directory);store=Store(root/'db')
        store.confirm('subject','Akshay Damle',{'occupation':'student','city':'Thane','college':'NMIMS','employer':'Anix AI'},True,True)
        return Engine(store,'subject',root/'cache','offline')

    def profile(self, handle, **values):
        data=dict(login=handle,type='User',name=None,bio=None,company=None,location=None,blog=None)
        data.update(values)
        url='https://api.github.com/users/'+handle
        response=Response(url,200,json.dumps(data),{},'2026-01-01T00:00:00Z','ok')
        return Page('https://github.com/'+handle,response,data['name'] or '',json.dumps(data),raw=data)

    def test_bound_profile_records_fields_and_context_match_without_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);page=self.profile('other',name='Akshay Damle',bio='Student',location='Thane')
            node=engine.add(page.url,engine.root,'seed',page.response,'search lead',0)
            self.assertTrue(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'context_match')
            self.assertIn('ownership remains unverified',node.namesake_reason)
            fact=next(f for f in node.facts if f.get('type')=='namesake_check')
            self.assertEqual(fact['fields_values'],{'name':'Akshay Damle','bio':'Student','company':None,'location':'Thane','blog':None})
            self.assertEqual(fact['tokens_found'],['student','thane'])
            self.assertEqual(fact['source_hash'],page.response.body_hash)

    def test_no_matching_fields_remains_namesake(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);page=self.profile('other',name='Akshay Damle')
            node=engine.add(page.url,engine.root,'seed',page.response,'search lead',0)
            self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'possible_namesake')
            self.assertEqual(node.facts[-1]['tokens_found'],[])
            self.assertIsNone(node.facts[-1]['fields_values']['company'])
            self.assertEqual(node.facts[-1]['context_mismatches'],[])

    def test_explicit_context_mismatch_excludes_even_with_exact_name_and_bio_token(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);page=self.profile('other',name='Akshay Damle',bio='Student',
                location='Bengaluru',company='JPMorgan')
            node=engine.add(page.url,engine.root,'seed',page.response,'search lead',0)
            self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'excluded')
            self.assertEqual({m['subject_field'] for m in node.facts[-1]['context_mismatches']},{'city','employer'})

    def test_no_context_values_do_not_create_a_hard_exclusion(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);page=self.profile('other',name='Different Person')
            node=engine.add(page.url,engine.root,'seed',page.response,'search lead',0)
            self.assertFalse(asyncio.run(engine.async_context_gate(node,page)))
            self.assertEqual(node.namesake_status,'possible_namesake')
            self.assertEqual(node.facts[-1]['context_mismatches'],[])

    def test_unbound_or_missing_full_profile_is_refetched_and_cannot_match(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=self.engine(directory);page=self.profile('other',name='Akshay Damle')
            node=engine.add(page.url,engine.root,'seed',page.response,'search lead',0)
            unbound=self.profile('someoneelse',name='Akshay Damle')
            with patch.object(engine.providers,'async_profile',AsyncMock(return_value=unbound)) as fetch:
                self.assertFalse(asyncio.run(engine.async_context_gate(node,unbound)))
                fetch.assert_awaited_once()
            self.assertEqual(node.namesake_status,'context_unavailable')
            self.assertFalse(node.facts)


if __name__=='__main__': unittest.main()
