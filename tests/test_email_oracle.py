"""Synthetic oracle transport/gate tests. No real mailbox lookup or mail delivery."""
import asyncio
import json
import sqlite3
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock,patch
from unincognito.email_oracle import OracleTransport,MOZILLA_ENDPOINT,validate_oracle_options
from unincognito.email_sources import EmailSources
from unincognito.email_verification import EmailVerifier
from unincognito.store import Store


class EmailOracleTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup);self.root=Path(self.folder.name)
        self.store=Store(self.root/'db');self.store.confirm('self','SYNTHETIC oracle adult',{},True,True,self_owned=True)
        self.address='Owner@example.org'
        with patch.dict('os.environ',{'UNINCOGNITO_SMTP_HOST':'smtp.example.org','UNINCOGNITO_SMTP_FROM':'sender@example.org'}),patch('unincognito.email_verification.deliver_code') as capture:
            challenge=EmailVerifier(self.store).issue('self',self.address,True)
        EmailVerifier(self.store).verify('self',challenge['challenge_id'],capture.call_args.args[2])

    def sources(self,cache='cache',**kwargs):
        return EmailSources(self.store,'self',self.address,self.root/cache,oracle_enabled=True,oracle_sites=['mozilla'],acknowledge_oracle_warning=True,**kwargs)

    def test_three_opt_ins_types_unknown_and_excluded_sites_refuse_before_cache(self):
        cases=[dict(oracle_enabled=True),dict(oracle_enabled=True,oracle_sites=['mozilla']),
            dict(oracle_enabled=False,oracle_sites=['mozilla']),dict(oracle_enabled='true'),
            dict(oracle_enabled=True,oracle_sites=['microsoft'],acknowledge_oracle_warning=True),
            dict(oracle_enabled=True,oracle_sites=['auth0'],acknowledge_oracle_warning=True),
            dict(oracle_enabled=True,oracle_sites=['invented'],acknowledge_oracle_warning=True)]
        for index,options in enumerate(cases):
            target=self.root/('refused-'+str(index))
            with self.subTest(options=options),self.assertRaises((PermissionError,ValueError)):
                EmailSources(self.store,'self',self.address,target,**options)
            self.assertFalse(target.exists())

    def test_unverified_mailbox_cannot_reach_any_oracle_transport(self):
        target=self.root/'unverified'
        with self.assertRaises(PermissionError):EmailSources(self.store,'self','other@example.org',target,oracle_enabled=True,oracle_sites=['mozilla'],acknowledge_oracle_warning=True)
        self.assertFalse(target.exists())

    def test_disabled_channel_makes_no_lookup(self):
        source=EmailSources(self.store,'self',self.address,self.root/'disabled')
        with patch.object(OracleTransport,'_request',AsyncMock()) as request:result=asyncio.run(source.oracle())
        request.assert_not_awaited();self.assertEqual(result['state'],'not_requested');self.assertEqual(result['rows'],[])

    def test_positive_and_negative_signals_project_and_replay_exact_mailbox_payload(self):
        for index,exists in enumerate((True,False)):
            source=self.sources('signal-'+str(index))
            request=AsyncMock(return_value=(200,{'content-type':'application/json','set-cookie':'SECRET_COOKIE'},json.dumps({'exists':exists,'authHint':'PRIVATE_SENTINEL'}).encode()))
            with patch('unincognito.net.check_public'),patch('unincognito.net.Transport._request',request):result=asyncio.run(source.oracle())
            self.assertEqual(result['state'],'ok');self.assertIs(result['rows'][0]['exists'],exists)
            self.assertEqual(request.call_args.args[:2],('POST',MOZILLA_ENDPOINT));self.assertEqual(request.call_args.args[4],5)
            self.assertEqual(json.loads(request.call_args.args[3]),{'email':self.address})
            self.assertEqual(source.net.used,1);self.assertEqual(len(source.net.http_attempts),1)
            for path in (self.root/('signal-'+str(index))).rglob('*'):
                if path.is_file():
                    raw=path.read_bytes();self.assertNotIn(b'PRIVATE_SENTINEL',raw);self.assertNotIn(b'SECRET_COOKIE',raw);self.assertNotIn(self.address.encode(),raw)
            source.net.mode='offline';replay=asyncio.run(source.oracle())
            self.assertEqual(replay['rows'][0]['quote'],result['rows'][0]['quote'])
            self.assertEqual(request.await_count,1)

    def test_one_attempt_for_403_429_503_and_no_redirect_following(self):
        for status in (403,429,503,302):
            source=self.sources('status-'+str(status))
            headers={'content-type':'text/html','location':'https://api.accounts.firefox.com/v1/account/login'}
            request=AsyncMock(return_value=(status,headers,b'Access response'))
            with patch('unincognito.net.check_public'),patch('unincognito.net.Transport._request',request):result=asyncio.run(source.oracle())
            request.assert_awaited_once();self.assertNotEqual(result['state'],'no_match')
            self.assertIsNone(result['rows'][0]['exists']);self.assertIn(str(status),result['rows'][0]['quote'])

    def test_boolean_schema_does_not_accept_numbers_strings_or_missing_values(self):
        for index,data in enumerate(({'exists':1},{'exists':'false'},{},[],None)):
            source=self.sources('malformed-'+str(index))
            with patch('unincognito.net.check_public'),patch('unincognito.net.Transport._request',AsyncMock(return_value=(200,{'content-type':'application/json'},json.dumps(data).encode()))):
                result=asyncio.run(source.oracle())
            self.assertEqual(result['state'],'malformed');self.assertIsNone(result['rows'][0]['exists'])

    def test_rate_reservation_is_shared_and_refusal_does_not_invent_http_429(self):
        net=OracleTransport(self.root/'quota')
        self.assertTrue(net.reserve());self.assertFalse(OracleTransport(self.root/'quota').reserve())
        source=self.sources('quota-flow');request=AsyncMock(return_value=(200,{'content-type':'application/json'},b'{"exists":true}'))
        with patch('unincognito.net.check_public'),patch('unincognito.net.Transport._request',request),patch('unincognito.email_oracle.time.time',return_value=2000000000):
            first=asyncio.run(source.oracle());second=asyncio.run(source.oracle())
            with patch.object(OracleTransport,'cached',return_value=None):third=asyncio.run(source.oracle())
        self.assertEqual(first['state'],'ok');self.assertEqual(second['state'],'ok')
        self.assertEqual(third['state'],'rate_limited');self.assertEqual(third['rows'],[])
        request.assert_awaited_once();self.assertEqual(len(source.net.http_attempts),1)

    def test_five_second_deadline_cancels_one_attempt_and_records_no_fake_http_status(self):
        source=self.sources('deadline')
        async def stalled(*args):await asyncio.sleep(30)
        started=time.monotonic()
        with patch('unincognito.net.check_public'),patch('unincognito.net.Transport._request',stalled):result=asyncio.run(source.oracle())
        self.assertLess(time.monotonic()-started,6.5);self.assertEqual(result['state'],'unavailable')
        self.assertEqual(len(source.net.http_attempts),1);self.assertEqual(source.net.http_attempts[0]['status'],0)
        self.assertEqual(source.net.http_attempts[0]['error'],'DeadlineExceeded')

    def test_inflight_revocation_prevents_receipt_persistence(self):
        source=self.sources('revocation')
        async def revoke(*args):
            self.store.revoke('self');return 200,{'content-type':'application/json'},b'{"exists":true}'
        with patch('unincognito.net.check_public'),patch('unincognito.net.Transport._request',revoke),self.assertRaises(PermissionError):asyncio.run(source.oracle())
        self.assertFalse(list((self.root/'revocation/oracle').glob('*.json')))

    def test_quota_storage_failure_does_not_count_as_a_network_request(self):
        source=self.sources('quota-error');request=AsyncMock()
        with patch('unincognito.net.check_public'),patch.object(OracleTransport,'reserve',side_effect=sqlite3.OperationalError('test-only locked database')),patch('unincognito.net.Transport._request',request):
            result=asyncio.run(source.oracle())
        self.assertEqual(result['state'],'unavailable');self.assertEqual(result['rows'],[])
        self.assertEqual(source.net.used,0);self.assertEqual(source.net.http_attempts,[]);request.assert_not_awaited()
