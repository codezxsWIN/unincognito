"""Replay the actual reserved-domain wire receipt, not a generated response."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from unincognito.net import Response,Transport
from unincognito.providers import Providers


class RecordedRdapDomainTests(unittest.TestCase):
    def test_reserved_domain_receipt_round_trips_transport_and_native_parser(self):
        fixture=Path(__file__).resolve().parents[1]/'fixtures/recorded-rdap/domain-example-org.json'
        record=json.loads(fixture.read_text(encoding='utf-8'))
        receipt=Response(**record['response'])
        self.assertEqual(receipt.status,200)
        self.assertEqual(receipt.url,'https://rdap.org/domain/example.org')
        self.assertEqual(receipt.resolved_url,'https://rdap.publicinterestregistry.org/rdap/domain/example.org')
        self.assertEqual(hashlib.sha256(receipt.body.encode()).hexdigest(),receipt.body_hash)
        original=json.loads(receipt.body)
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');net.put(receipt)
            before={p.relative_to(folder):p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()}
            page=Providers(net).profile(receipt.url)
            self.assertEqual(page.response.state,'ok')
            self.assertEqual(page.response.body_hash,receipt.body_hash)
            self.assertEqual(page.response.fetched_at,receipt.fetched_at)
            observation=page.raw['registry_observation']
            fields=json.loads(observation['quote'])
            self.assertEqual(fields['ldhName'],'example.org')
            self.assertEqual(fields['objectClassName'],'domain')
            self.assertEqual(fields['status'],original['status'])
            self.assertEqual(fields['events'],original['events'])
            self.assertTrue(any(e['eventAction']=='registration' for e in fields['events']))
            self.assertEqual(page.links,[]);self.assertEqual(page.emails,[])
            self.assertFalse(observation['identity_claim'])
            self.assertFalse(page.raw['context_is_biographical'])
            self.assertEqual(net.http_attempts,[])
            self.assertEqual(before,{p.relative_to(folder):p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()})
