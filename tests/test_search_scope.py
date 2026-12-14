import json
import unittest
from unincognito.net import Response
from unincognito.providers import groq_results

class SearchScopeTests(unittest.TestCase):
    def response(self,arguments):
        data=dict(choices=[dict(message=dict(executed_tools=[dict(type='browser_search',name='browser.search',arguments=json.dumps(arguments),search_results=dict(results=[dict(url='https://example.org/profile',content='')]))]))])
        return Response('https://api.groq.com',200,json.dumps(data),{},'2026-01-01','ok',request_body=json.dumps(dict(messages=[dict(content='"Owned Adult"')])))

    def test_filtered_search_retains_leads_without_general_scope_or_rarity_credit(self):
        r=self.response(dict(query='"Owned Adult"',source='news'))
        self.assertEqual(len(groq_results(r)),1)
        self.assertEqual(r.state,'unknown')
        self.assertIn('source filter',r.note)
        self.assertEqual(r.search_metadata[0]['source_filter'],'news')
        self.assertEqual(r.search_metadata[0]['empty_snippets'],1)

    def test_rewritten_and_unrecorded_queries_are_incomplete(self):
        for args in [dict(query='Owned Adult'),{}]:
            r=self.response(args);self.assertEqual(len(groq_results(r)),1)
            self.assertEqual(r.state,'unknown')
            self.assertIn('incomplete search scope',r.note)

    def test_unfiltered_exact_query_keeps_actual_execution_metadata(self):
        r=self.response(dict(query='"Owned Adult"'))
        groq_results(r)
        self.assertEqual(r.state,'ok')
        self.assertTrue(r.search_metadata[0]['exact_requested_query'])
        self.assertIsNone(r.search_metadata[0]['source_filter'])
        self.assertIn('completeness is not established',r.search_metadata[0]['coverage'])
