"""Recorded vendor diagnostic errors; not real quota/maintenance incidents."""
import asyncio,hashlib,json,tempfile,unittest
from pathlib import Path
from unincognito.net import Response,Transport
from unincognito.providers import Providers
from unincognito.registry_adapters import _stack_payload

class RecordedStackErrorTests(unittest.TestCase):
    def replay(self,error_id,state):
        path=Path(__file__).resolve().parents[1]/'fixtures/recorded-stack-api'/('diagnostic-'+str(error_id)+'.json')
        record=json.loads(path.read_text());response=Response(**record['response'])
        self.assertIn('diagnostic simulation',record['scope'])
        self.assertEqual(response.status,400)
        self.assertEqual(hashlib.sha256(response.body.encode()).hexdigest(),record['stored_body_sha256'])
        with tempfile.TemporaryDirectory() as folder:
            Transport(folder,'offline').put(response)
            reader=Transport(folder,'offline')
            replay=asyncio.run(reader.async_get(response.url,api=True))
            self.assertIsNone(_stack_payload(Providers(reader),replay))
            self.assertEqual((replay.status,replay.state),(400,state))
            self.assertEqual(replay.url,response.url)
            self.assertEqual(replay.fetched_at,response.fetched_at)
            self.assertEqual(replay.body_hash,record['stored_body_sha256'])
            self.assertEqual(reader.cached(response.url).state,'unknown')
            self.assertEqual(reader.http_attempts,[]);self.assertEqual(reader.used,0)
            self.assertTrue(reader.events[0]['cached'])
            self.assertEqual(reader.cooldown_remaining('api.stackexchange.com'),0)

    def test_recorded_diagnostic_throttle_replays_as_rate_limited(self):self.replay(502,'rate_limited')
    def test_recorded_diagnostic_maintenance_replays_as_unavailable(self):self.replay(503,'unavailable')
