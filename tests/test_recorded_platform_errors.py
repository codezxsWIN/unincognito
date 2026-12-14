"""20 recorded negative/access cases through adapters or explicit legacy routes.

These are IP-redacted responses from the operator-authorized own-seed run.
They are not developer-canary records or proof of positive profile parsing.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unincognito.net import Transport,Response,run_sync
from unincognito.providers import Providers,Page
from unincognito.platform_registry import identify_profile
from unincognito.model import identity

FIXTURES=Path(__file__).resolve().parents[1]/'fixtures/recorded-platform-errors'
MANIFEST=json.loads((FIXTURES/'manifest.json').read_text(encoding='utf-8'))
assert len(MANIFEST['cases'])==20
assert len({case['platform'] for case in MANIFEST['cases']})==20


class RecordedPlatformErrorTests(unittest.TestCase):
    pass


def recorded_case(entry):
    def test(self):
        case=json.loads((FIXTURES/entry['file']).read_text(encoding='utf-8'))
        self.assertIn('no developer canaries',case['source_subject'])
        self.assertEqual(case['platform'],entry['platform'])
        self.assertIn(case['expected_state'],('absent','blocked','unknown'))
        with tempfile.TemporaryDirectory() as folder:
            writer=Transport(folder,'offline')
            for receipt in case['receipts']:
                response=Response(**receipt['response'])
                self.assertEqual(hashlib.sha256(response.body.encode()).hexdigest(),receipt['stored_body_sha256'])
                self.assertEqual(response.body_hash,receipt['stored_body_sha256'])
                self.assertEqual(len(receipt['original_decoded_body_sha256']),64)
                self.assertLessEqual(set(response.headers),{'content-type'})
                writer.put(response)
            # New transport reads the persisted blobs and metadata, not the
            # in-memory objects. No network function is mocked or replaced.
            reader=Transport(folder,'offline')
            if case.get('replay_kind')=='legacy_endpoint':
                # Preserve the captured HTML URL. It is not a receipt from the
                # subsequently introduced RSS endpoint and must not be relabelled.
                page=Page(case['profile_url'],run_sync(reader.async_get(case['profile_url'])))
            else:page=Providers(reader).profile(case['profile_url'])
            self.assertEqual(page.response.state,case['expected_state'])
            self.assertGreater(page.response.status,0,'A missing cache entry cannot pass as a recorded case')
            if case.get('replay_kind')=='legacy_resource':
                self.assertIsNone(identify_profile(case['profile_url']))
                self.assertEqual(identity(case['profile_url'])[0],'web')
                self.assertNotIn('registry_observation',page.raw)
                self.assertEqual(page.response.body_hash,hashlib.sha256(page.response.body.encode()).hexdigest())
            elif case.get('replay_kind')=='legacy_endpoint':
                platform,_=identify_profile(case['profile_url'])
                self.assertEqual(platform.id,case['platform'])
                self.assertNotEqual(platform.endpoint('akshaydamle'),case['profile_url'])
                self.assertEqual(page.response.url,case['profile_url'])
                self.assertNotIn('registry_observation',page.raw)
                self.assertEqual(page.response.body_hash,hashlib.sha256(page.response.body.encode()).hexdigest())
            else:
                observation=page.raw['registry_observation']
                self.assertEqual(observation['platform'],case['platform'])
                self.assertFalse(observation['identity_claim'])
                self.assertEqual(observation['http_status'],page.response.status)
                self.assertEqual(observation['body_hash'],hashlib.sha256(page.response.body.encode()).hexdigest())
                self.assertTrue(observation['quote'].strip())
                self.assertIn(observation['quote'],page.response.body)
            if page.response.status in (400,401,403,429):self.assertNotEqual(page.response.state,'absent')
            self.assertFalse(page.name);self.assertEqual(page.links,[])
            self.assertEqual(reader.http_attempts,[]);self.assertEqual(reader.used,0)
            self.assertTrue(reader.events);self.assertTrue(all(event['cached'] for event in reader.events))
    return test


for entry in MANIFEST['cases']:
    setattr(RecordedPlatformErrorTests,'test_recorded_'+entry['platform'],recorded_case(entry))
