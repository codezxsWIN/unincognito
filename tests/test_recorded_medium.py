"""Actual own-seed candidate RSS receipt; cross-platform ownership unconfirmed."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from unincognito.net import Response,Transport
from unincognito.providers import Providers


class RecordedMediumTests(unittest.TestCase):
    def test_candidate_feed_replays_native_parser_without_claiming_operator_ownership(self):
        fixture=Path(__file__).resolve().parents[1]/'fixtures/recorded-medium/own-seed-candidate-feed.json'
        record=json.loads(fixture.read_text(encoding='utf-8'))
        self.assertFalse(record['operator_confirmed'])
        self.assertIn('ownership is unconfirmed',record['scope'])
        receipt=Response(**record['response'])
        self.assertEqual(receipt.url,'https://medium.com/feed/@akshaydamle')
        self.assertEqual(receipt.status,200)
        self.assertEqual(receipt.body_hash,hashlib.sha256(receipt.body.encode()).hexdigest())
        with tempfile.TemporaryDirectory() as folder:
            writer=Transport(folder,'offline');writer.put(receipt)
            before={p.relative_to(folder):p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()}
            reader=Transport(folder,'offline');page=Providers(reader).profile(record['profile_url'])
            self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Akshay Damle')
            fields=json.loads(page.raw['account_quote'])
            self.assertEqual(fields['title'],'Stories by Akshay Damle on Medium')
            self.assertEqual(fields['self_link'],'https://medium.com/@akshaydamle/feed')
            self.assertTrue(fields['link'].startswith(record['profile_url']+'?source=rss-'))
            self.assertEqual(page.raw['rss_item_count'],0);self.assertEqual(page.raw['published_resources'],[])
            self.assertEqual(page.links,[]);self.assertEqual(page.emails,[])
            observation=page.raw['registry_observation']
            self.assertEqual(observation['source_url'],receipt.url)
            self.assertEqual(observation['body_hash'],receipt.body_hash)
            self.assertEqual(observation['fetched_at'],receipt.fetched_at)
            self.assertFalse(observation['identity_claim'])
            self.assertEqual(reader.http_attempts,[]);self.assertTrue(all(e['cached'] for e in reader.events))
            self.assertEqual(before,{p.relative_to(folder):p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()})
