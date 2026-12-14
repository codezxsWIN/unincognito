"""Exercise the engine's registration pivot with the real parser and transport."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.model import registrable_domain,source_family
from unincognito.net import Response
from unincognito.store import Store

STAMP='2026-01-01T00:00:00Z'


class DomainPivotTests(unittest.TestCase):
    def prepare(self,directory,url='https://about.example.org/'):
        store=Store(Path(directory)/'db')
        store.confirm('subject','Synthetic Person',{'occupation':'Student'},True,True,seed_profiles=[url])
        engine=Engine(store,'subject',Path(directory)/'cache','offline')
        source=Response(url,200,'My website',{},STAMP,'ok')
        node=engine.add(url,engine.root,'seed',source,'Provided profile',0);node.provided_seed=True
        return engine,node

    def test_registration_uses_icann_apex_without_collapsing_source_families(self):
        for url,expected in [('https://about.example.org/','example.org'),
                             ('https://about.example.co.uk/','example.co.uk'),
                             ('https://person.github.io/','github.io'),
                             ('https://b\u00fccher.de/','xn--bcher-kva.de')]:
            with self.subTest(url=url):self.assertEqual(registrable_domain(url),expected)
        self.assertEqual(source_family('https://person.github.io/'),'https://person.github.io')
        for url in ('https://localhost/','https://com/','https://127.0.0.1/'):
            with self.subTest(url=url),self.assertRaises(ValueError):registrable_domain(url)

    def test_engine_uses_actual_recorded_rdap_parser_and_retains_registration_fact(self):
        record=json.loads((Path(__file__).resolve().parents[1]/'fixtures/recorded-rdap/domain-example-org.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            engine,node=self.prepare(directory)
            receipt=Response(**record['response']);engine.net.put(receipt)
            with patch('httpx.AsyncClient.send',side_effect=AssertionError('offline attempted HTTP')):
                asyncio.run(engine.async_domain_records(node));asyncio.run(engine.async_domain_records(node))
            fact=next(f for f in node.facts if f['type']=='domain_registration')
            self.assertEqual(fact['domain'],'example.org');self.assertEqual(fact['published_host'],'about.example.org')
            self.assertEqual(fact['source_hash'],receipt.body_hash);self.assertEqual(fact['fetched_at'],receipt.fetched_at)
            self.assertEqual(json.loads(fact['quote'])['ldhName'],'example.org')
            self.assertFalse(fact['identity_claim']);self.assertNotIn('entities',fact['quote'])
            self.assertEqual([e['url'] for e in engine.net.events],['https://rdap.org/domain/example.org'])
            self.assertEqual(engine.net.http_attempts,[])

    def test_access_failure_remains_visible_without_parsing_or_contact_pivot(self):
        for status,state in [(403,'blocked'),(429,'rate_limited'),(503,'unavailable')]:
            with self.subTest(status=status),tempfile.TemporaryDirectory() as directory:
                engine,node=self.prepare(directory)
                engine.net.put(Response('https://rdap.org/domain/example.org',status,'{"errorCode":'+str(status)+'}',{},STAMP,state))
                asyncio.run(engine.async_domain_records(node))
                fact=next(f for f in node.facts if f['type']=='domain_registration')
                self.assertEqual(fact['state'],state);self.assertEqual(fact['http_status'],status)
                self.assertEqual(list(engine.nodes),[node.url]);self.assertEqual(engine.net.http_attempts,[])
