"""Real public-canary API error replay. No mailbox grant is created or bypassed."""
import asyncio,hashlib,json,tempfile,unittest
from pathlib import Path
from unincognito.email_public import gravatar_observations
from unincognito.net import Transport,Response


class RecordedGravatarEmailTests(unittest.TestCase):
    def test_public_profile_404_replays_without_claiming_registration_absence(self):
        fixture=Path(__file__).resolve().parents[1]/'fixtures/recorded-email/gravatar-no-public-profile.json'
        record=json.loads(fixture.read_text(encoding='utf-8'))
        expected=hashlib.sha256(record['query_mailbox'].strip().lower().encode()).hexdigest()
        self.assertEqual(record['expected_sha256'],expected)
        receipt=Response(**record['response'])
        self.assertEqual(receipt.url,'https://api.gravatar.com/v3/profiles/'+expected)
        self.assertEqual(receipt.status,404)
        self.assertEqual(receipt.body_hash,hashlib.sha256(receipt.body.encode()).hexdigest())
        self.assertEqual(json.loads(receipt.body),{'error':'Profile not found'})
        with tempfile.TemporaryDirectory() as folder:
            writer=Transport(folder,'offline');writer.put(receipt)
            before={p.relative_to(folder):p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()}
            reader=Transport(folder,'offline');response=asyncio.run(reader.async_get(receipt.url,api=True))
            parsed=gravatar_observations(response,expected)
            self.assertEqual(parsed['state'],'no_match');self.assertEqual(parsed['rows'],[])
            self.assertIn('registration',parsed['note'])
            self.assertEqual(response.body_hash,receipt.body_hash);self.assertEqual(response.fetched_at,receipt.fetched_at)
            self.assertEqual(reader.http_attempts,[]);self.assertTrue(all(e['cached'] for e in reader.events))
            self.assertEqual(before,{p.relative_to(folder):p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()})
