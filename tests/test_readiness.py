import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from unincognito.net import Transport
from unincognito.server import provider_readiness

class ReadinessTests(unittest.TestCase):
    def test_configuration_exposes_no_secret_and_makes_no_request(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ', {'GROQ_API_KEY':'test-secret'}, clear=True), patch.object(Transport, '_request') as request:
            result=provider_readiness(directory)
            self.assertEqual(result['state'],'configured_not_validated')
            self.assertNotIn('test-secret',json.dumps(result))
            request.assert_not_called()
            Transport(directory).remember_cooldown('api.groq.com',120)
            self.assertEqual(provider_readiness(directory)['state'],'cooldown')

    def test_missing_and_invalid_configuration_are_explicit(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{},clear=True):
            self.assertEqual(provider_readiness(directory)['state'],'missing_key')
            with patch.dict('os.environ',{'UNINCOGNITO_SEARCH_PROVIDER':'unsupported'}):
                self.assertEqual(provider_readiness(directory)['state'],'invalid_configuration')

    def test_expiry_and_concurrent_deadlines(self):
        with tempfile.TemporaryDirectory() as directory:
            Transport(directory).remember_cooldown('api.example.org',1)
            with patch('unincognito.net.time.time',return_value=time.time()+5):
                self.assertEqual(Transport(directory).cooldown_remaining('api.example.org'),0)
            def write(seconds):
                Transport(directory).remember_cooldown('api.example.org',seconds)
            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(write,[10,120,30]))
            remaining=Transport(directory).cooldown_remaining('api.example.org')
            self.assertGreater(remaining,110)
            self.assertLessEqual(remaining,120)
