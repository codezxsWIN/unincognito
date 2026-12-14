import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from unincognito.identity_intake import identifier_seed
from unincognito.engine import Engine
from unincognito.gmail_source import gmail_snapshot
from unincognito.model import digest,source_family
from unincognito.net import Response
from unincognito.store import Store


class IdentifierIntakeTests(unittest.TestCase):
    def test_preserves_dots_dashes_and_unicode_without_turning_email_into_a_name(self):
        self.assertEqual(identifier_seed({'seed_email':'some.name+tag@gmail.com'}),('some.name+tag','some.name+tag@gmail.com'))
        self.assertEqual(identifier_seed({'seed_username':'naïve.name-3'}),('naïve.name-3',''))

    def test_malformed_or_conflicting_identifiers_cannot_bypass_intake(self):
        for context in ({'seed_email':'invalid'},{'seed_username':'foo site:example.com'},{'seed_username':[]},{'seed_email':'a@b.com','seed_username':'other'}):
            with self.subTest(context=context),self.assertRaises(ValueError):identifier_seed(context)

    def test_email_seed_uses_public_sources_without_probing_an_unobserved_local_part(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db')
            store.confirm('s','someone@example.org',{'seed_email':'someone@example.org'},True,True)
            engine=Engine(store,'s',Path(directory)/'cache','offline')
            calls=[]
            async def probe(anchor):
                calls.append((anchor.handle,anchor.url,engine.pages[anchor.url].response.state))
            with patch.object(engine,'async_probe_handle',side_effect=probe),patch.object(engine,'async_public_email_sources',AsyncMock()) as search,patch.object(engine.providers,'async_discover',AsyncMock(side_effect=AssertionError('Email was sent to name discovery'))):
                asyncio.run(engine.async_seed())
            self.assertEqual(calls,[])
            self.assertEqual(search.call_args.args,('someone@example.org',))
            self.assertFalse(engine.nodes);self.assertNotIn(engine.root,engine.pages)

    def test_name_search_still_requires_identity_context(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('s','Common Name',{},True,True)
            with self.assertRaises(ValueError):Engine(store,'s',Path(directory)/'cache','live')

    def test_email_query_can_retain_handle_url_when_search_provider_has_no_snippet(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('s','sample@example.org',{'seed_email':'sample@example.org'},True,True)
            engine=Engine(store,'s',Path(directory)/'cache','offline')
            response=Response('https://api.search.brave.com/res/v1/web/search',200,'{}',{},'2026-01-01T00:00:00Z','ok')
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(response,[{'url':'https://github.com/sample','title':'Example Person'}]))):
                nodes=asyncio.run(engine.async_search('"sample@example.org"',engine.root,'email',0))
            self.assertEqual(len(nodes),1)
            self.assertEqual(nodes[0].evidence[0].observation_type,'search_provider_record')
            self.assertFalse(nodes[0].evidence[0].hard)

    def test_operator_input_scores_as_one_local_family_and_stops_before_name_gating(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('s','sample@example.org',{'seed_email':'sample@example.org'},True,True)
            engine=Engine(store,'s',Path(directory)/'cache','offline',review_only=True)
            source=Response(engine.root,0,'{"identifier":"sample"}',{},'2026-01-01T00:00:00Z','operator_input')
            node=engine.add('https://github.com/sample',engine.root,'handle',source,'sample',0,group=engine.root,observation_type='operator_input')
            node.operator_decision='needs_review'
            with patch.object(engine,'async_seed',AsyncMock()),patch.object(engine,'async_context_gate',AsyncMock(side_effect=AssertionError('Identifier compared as a name'))):
                result=engine.run()
            self.assertEqual(source_family(engine.root),'operator-input')
            self.assertEqual(result['state'],'awaiting-review')
            self.assertEqual(result['requests'],0)
            candidate=next(item for item in result['graph']['nodes'] if item['url']==node.url)
            self.assertLess(candidate['score'],.5)

    def test_gmail_snapshot_rejects_changed_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            row=dict(source_url='https://mail.google.com/mail/u/0/#all/abc123',quote='Account created',subject='Account notice',sender='noreply@example.org',observed_at='2026-01-01T00:00:00Z')
            row['source_hash']=digest(json.dumps(row,sort_keys=True,ensure_ascii=False).encode())
            data=dict(source='gmail_connector_snapshot',records=[row]);path=Path(directory)/'connected-gmail.json';path.write_text(json.dumps(data))
            self.assertEqual(gmail_snapshot(Path(directory))['state'],'imported_snapshot')
            row['quote']='changed';path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):gmail_snapshot(Path(directory))
