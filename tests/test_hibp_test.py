"""Protocol tests use mocked HTTP; the hibp-test CLI makes real network calls."""
import asyncio
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from unincognito.cli import main
from unincognito.email_sources import hibp_account_projector
from unincognito.hibp_test import run_hibp_test
from unincognito.net import Transport


class HibpPublicTestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_vendor_test_entrypoint_rejects_real_addresses_and_private_override(self):
        net = Transport(self.root/'cache')
        with patch.object(net, '_request', AsyncMock()) as request:
            with self.assertRaises(ValueError):
                asyncio.run(net.async_hibp_test_account('someone@gmail.com', hibp_account_projector))
            with self.assertRaises(PermissionError):
                asyncio.run(net.async_get('https://haveibeenpwned.com/api/v3/breachedaccount/someone%40gmail.com?truncateResponse=false',
                    api=True, _projection=hibp_account_projector, _hibp_account=('someone@gmail.com', '0'*32), _hibp_test=True))
            with self.assertRaises(PermissionError):
                asyncio.run(net.async_hibp_account('account-exists@hibp-integration-tests.com', hibp_account_projector, '0'*32))
        request.assert_not_awaited()

    def test_cli_uses_actual_parsing_and_writes_test_labels_without_a_store(self):
        raw = json.dumps([dict(Name='Synthetic', Title='Synthetic breach', Domain='example.org',
                              BreachDate='2026-01-01', DataClasses=['Email addresses'])]).encode()
        request = AsyncMock(return_value=(200, {'content-type':'application/json'}, raw))
        output = self.root/'evidence.json'
        stdout = io.StringIO()
        with patch('unincognito.net.check_public'), patch.object(Transport, '_request', request), \
             patch('unincognito.cli.Store', side_effect=AssertionError('Vendor tests must not create verified-mailbox records')), \
             redirect_stdout(stdout):
            code = main(['hibp-test', '--case', 'account-exists', '--cache', str(self.root/'cache'), '--out', str(output)])
        self.assertEqual(code, 0)
        result = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(result, json.loads(stdout.getvalue()))
        self.assertTrue(result['test_data'])
        self.assertFalse(result['mailbox_control_verified'])
        self.assertEqual(result['requests'], 1)
        self.assertEqual(result['http_attempts'][0]['status'], 200)
        row = result['results'][0]['channel']['rows'][0]
        self.assertTrue(row['test_data'])
        self.assertEqual(row['quote'], 'Breach Synthetic breach (2026-01-01) exposed Email addresses')
        self.assertEqual(request.call_args.args[2]['hibp-api-key'], '0'*32)
        self.assertNotIn('0'*32, output.read_text(encoding='utf-8'))
        self.assertEqual(result['results'][0]['site_table'][0]['registration_status'], 'unknown')

    def test_opt_out_404_is_a_result_without_a_negative_registration_claim(self):
        with patch('unincognito.net.check_public'), patch.object(Transport, '_request', AsyncMock(return_value=(404, {}, b''))):
            result = asyncio.run(run_hibp_test(self.root/'cache', ['opt-out']))
        case = result['results'][0]
        self.assertTrue(case['passed'])
        self.assertEqual(case['site_table'], [])
        self.assertEqual(case['channel']['rows'][0]['classification'], 'not_in_breaches')
        self.assertNotIn('not_registered', json.dumps(result))

    def test_unexpected_response_counts_fail_the_published_contract(self):
        output = self.root/'unexpected.json'
        with patch('unincognito.net.check_public'), patch.object(Transport, '_request', AsyncMock(return_value=(200, {}, b'[]'))), redirect_stdout(io.StringIO()):
            code = main(['hibp-test', '--case', 'account-exists', '--cache', str(self.root/'cache'), '--out', str(output)])
        self.assertEqual(code, 1)
        case = json.loads(output.read_text(encoding='utf-8'))['results'][0]
        self.assertEqual(case['breach_count'], 0)
        self.assertFalse(case['passed'])
