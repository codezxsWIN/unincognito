"""Recorded public negative response: no fabricated mailbox ownership grant."""
import asyncio,hashlib,json,tempfile,unittest
from pathlib import Path
from unincognito.net import Response,Transport
from unincognito.email_public import keyserver_observations


class RecordedKeyserverTests(unittest.TestCase):
    def test_recorded_negative_lookup_replays_through_cache_and_production_parser(self):
        fixture=Path(__file__).resolve().parents[1]/'fixtures/recorded-email/keyserver-no-result.json'
        record=json.loads(fixture.read_text(encoding='utf-8'))
        response=Response(**record['response'])
        self.assertEqual(response.status,404)
        self.assertEqual(response.body_hash,record['stored_body_sha256'])
        self.assertEqual(hashlib.sha256(response.body.encode()).hexdigest(),record['stored_body_sha256'])
        with tempfile.TemporaryDirectory() as folder:
            Transport(folder,'offline').put(response)
            reader=Transport(folder,'offline')
            replay=asyncio.run(reader.async_get(response.url,api=True))
            result=keyserver_observations(replay,record['query_mailbox'])
            self.assertEqual(result['state'],'no_match');self.assertEqual(result['rows'],[])
            self.assertIn('No account-registration',result['note'])
            self.assertEqual(replay.status,404);self.assertEqual(replay.body_hash,record['stored_body_sha256'])
            self.assertEqual(reader.http_attempts,[]);self.assertEqual(reader.used,0)
            self.assertTrue(reader.events[0]['cached'])
