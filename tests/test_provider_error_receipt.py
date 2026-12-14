"""Verify error evidence remains inspectable without exposing generated answers."""
import json,tempfile,unittest
from pathlib import Path
from unincognito.net import Response,Transport
from unincognito.server import receipt_view
from unincognito.store import Store

class ProviderErrorReceiptTests(unittest.TestCase):
    def test_saved_quota_error_is_visible_with_original_integrity_and_size(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db')
            store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True)
            error={'message':'Synthetic quota exhausted; retry later','code':'rate_limit_exceeded','type':'tokens'}
            body=json.dumps({'error':error,'choices':[{'message':{'content':'GENERATED ANSWER MUST STAY HIDDEN','reasoning':'HIDDEN REASONING'}}]})
            response=Response('https://api.groq.com/openai/v1/chat/completions#request-sha256='+'a'*64,429,body,{},'2026-01-01T00:00:00Z','rate_limited')
            net=Transport(root/'cache','offline');net.put(response)
            result={'subject_id':'s','mode':'offline','events':[{'url':response.url,'body_hash':response.body_hash,'status':429,'state':'rate_limited'}]}
            view=receipt_view(store,root/'cache',result,response.body_hash)
            self.assertEqual(view['view_kind'],'provider_error');self.assertEqual(json.loads(view['body']),{'error':error})
            self.assertEqual(view['integrity'],'verified');self.assertEqual(view['byte_count'],len(body.encode()))
            self.assertEqual(view['body_hash'],response.body_hash)
            self.assertNotIn('GENERATED ANSWER',view['body']);self.assertNotIn('HIDDEN REASONING',view['body'])

    def test_successful_search_still_excludes_the_generated_answer(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db');store.confirm('s','Synthetic Person',{},True,True)
            records=[{'type':'browser_search','output':'Synthetic actual executed-tool record'}]
            body=json.dumps({'choices':[{'message':{'executed_tools':records,'content':'HIDDEN GENERATED ANSWER'}}]})
            response=Response('https://api.groq.com/openai/v1/chat/completions',200,body,{},'2026-01-01T00:00:00Z','ok')
            Transport(root/'cache','offline').put(response)
            view=receipt_view(store,root/'cache',{'subject_id':'s','mode':'offline','events':[{'url':response.url,'body_hash':response.body_hash}]},response.body_hash)
            self.assertEqual(view['view_kind'],'executed_tool_records');self.assertEqual(json.loads(view['body']),records)
            self.assertNotIn('HIDDEN GENERATED',view['body'])
