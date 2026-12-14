import json
import tempfile
import unittest
from pathlib import Path
from unincognito.store import Store
from unincognito.net import Transport,Response
from unincognito.server import receipt_view

class ReceiptTests(unittest.TestCase):
    def test_receipt_is_bound_to_run_and_verified_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            net=Transport(root/'cache','offline');r=Response('https://api.example.org',200,'saved source',{},'2026-01-01','ok');net.put(r)
            result=dict(subject_id='self',mode='offline',events=[dict(url=r.url,body_hash=r.body_hash,fetched_at=r.fetched_at)])
            view=receipt_view(store,net.cache,result,r.body_hash)
            self.assertEqual(view['body'],'saved source');self.assertEqual(view['integrity'],'verified')
            self.assertNotIn('request_body',view);self.assertNotIn('headers',view)
            with self.assertRaises(FileNotFoundError):receipt_view(store,net.cache,result,'a'*64)
            with self.assertRaises(ValueError):receipt_view(store,net.cache,result,'../invalid')
            (net.cache/'bodies'/r.body_hash).write_text('changed',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'integrity'):receipt_view(store,net.cache,result,r.body_hash)
            store.revoke('self')
            with self.assertRaises(PermissionError):receipt_view(store,net.cache,result,r.body_hash)

    def test_provider_view_excludes_generated_urls_and_reasoning(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db');store.confirm('self','Consenting Adult',{},True,True)
            records=[dict(name='browser.search',search_results=dict(results=[dict(url='https://example.org/observed')]))]
            body=json.dumps(dict(choices=[dict(message=dict(content='Invented https://example.org/fake',reasoning='unverified reasoning',executed_tools=records))]))
            net=Transport(root/'cache','offline');r=Response('https://api.groq.com/openai/v1/chat/completions',200,body,{},'2026-01-01','ok');net.put(r)
            result=dict(subject_id='self',mode='offline',events=[dict(url=r.url,body_hash=r.body_hash)])
            view=receipt_view(store,net.cache,result,r.body_hash)
            self.assertEqual(view['view_kind'],'executed_tool_records')
            self.assertIn('https://example.org/observed',view['body'])
            self.assertNotIn('https://example.org/fake',view['body'])
            self.assertNotIn('unverified reasoning',view['body'])
            self.assertEqual(view['body_hash'],r.body_hash)
