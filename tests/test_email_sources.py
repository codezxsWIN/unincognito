"""Offline protocol/security tests, not proof of live delivery or breach results."""
import asyncio
import json
import os
from pathlib import Path
import re
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import AsyncMock,patch
from unincognito.email_verification import EmailVerifier
from unincognito.email_sources import EmailSources,email_hashes,hibp_projector,hibp_account_projector,merge_email_site_evidence
from unincognito.model import now
from unincognito.net import Response,Transport
from unincognito.store import Store


class EmailSourcesTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name);self.store=Store(self.root/'db')
        self.store.confirm('self','Synthetic protocol test',{},True,True,self_owned=True)
        self.address='Owner@example.org';self.sha1,self.sha256=email_hashes(self.address)

    def verified(self):
        # Test-only SMTP capture exercises the real verifier. There is no
        # production bypass or direct insertion of a verified-email grant.
        with patch.dict('os.environ',{'UNINCOGNITO_SMTP_HOST':'smtp.example.org','UNINCOGNITO_SMTP_FROM':'sender@example.org'}),patch('unincognito.email_verification.deliver_code') as delivery:
            issued=EmailVerifier(self.store).issue('self',self.address,True)
            code=delivery.call_args.args[2]
        EmailVerifier(self.store).verify('self',issued['challenge_id'],code)
        return EmailSources(self.store,'self',self.address,self.root/'cache')

    def test_unverified_mailbox_refused_before_transport_or_cache_creation(self):
        with patch('unincognito.email_sources.Transport') as transport:
            with self.assertRaises(PermissionError):EmailSources(self.store,'self',self.address,self.root/'cache')
            transport.assert_not_called()
        self.assertFalse((self.root/'cache').exists())

    def test_projection_saves_only_exact_match_and_rejects_duplicates(self):
        project=hibp_projector(self.sha1[6:])
        unrelated={'hashSuffix':'F'*34,'websites':['UNRELATED_PRIVATE_SENTINEL']}
        match={'hashSuffix':self.sha1[6:].lower(),'websites':['SyntheticBreach','SyntheticBreach']}
        result=project(json.dumps([unrelated,match]))
        self.assertNotIn('UNRELATED_PRIVATE_SENTINEL',result)
        self.assertEqual(json.loads(result)['websites'],['SyntheticBreach'])
        self.assertFalse(json.loads(project(json.dumps([unrelated])))['matched'])
        for payload in ({},[match,match],[{'hashSuffix':'bad'}],[dict(match,websites='invalid')]):
            with self.subTest(payload=payload),self.assertRaises(ValueError):project(json.dumps(payload))

    def test_real_transport_projects_before_any_receipt_or_body_hash_is_saved(self):
        sources=self.verified()
        raw=json.dumps([{'hashSuffix':'F'*34,'websites':['UNRELATED_PRIVATE_SENTINEL']},
            {'hashSuffix':self.sha1[6:],'websites':['SyntheticBreach']}]).encode()
        request=AsyncMock(return_value=(200,{'content-type':'application/json'},raw))
        with patch('unincognito.net.check_public'),patch.object(sources.net,'_request',request),patch.dict('os.environ',{'HIBP_API_KEY':'0'*32}):
            result=asyncio.run(sources.hibp())
        self.assertEqual(result['state'],'ok');self.assertEqual(result['rows'][0]['site'],'SyntheticBreach')
        url=request.call_args.args[1]
        self.assertEqual(url,'https://haveibeenpwned.com/api/v3/breachedaccount/range/'+self.sha1[:6])
        self.assertNotIn(self.address,url);self.assertNotIn('#',url)
        for path in (self.root/'cache').rglob('*'):
            if path.is_file():
                self.assertNotIn(b'UNRELATED_PRIVATE_SENTINEL',path.read_bytes())
                self.assertNotIn(b'F'*34,path.read_bytes())
        self.assertNotIn('UNRELATED_PRIVATE_SENTINEL',json.dumps(sources.net.events))
        sources.net.mode='offline'
        replay=asyncio.run(sources.hibp())
        self.assertEqual(replay['rows'],result['rows']);self.assertTrue(sources.net.events[-1]['cached'])
        self.assertEqual(request.await_count,1)

    def test_same_prefix_cache_is_partitioned_and_wrong_saved_binding_is_refused(self):
        sources=self.verified()
        url='https://haveibeenpwned.com/api/v3/breachedaccount/range/'+self.sha1[:6]+'#email-projection='+self.sha256
        sources.net.put(Response(url,200,json.dumps({'queried_suffix':'F'*34,'matched':True,'websites':['Wrong']}),{},now(),'ok',projection_type='hibp-email-match'))
        sources.net.mode='offline'
        result=asyncio.run(sources.hibp());self.assertEqual(result['state'],'malformed');self.assertEqual(result['rows'],[])
        other_url=url.split('#')[0]+'#email-projection='+'f'*64
        self.assertIsNone(sources.net.cached(other_url))

    def test_errors_are_not_absence_and_redirect_does_not_forward_key(self):
        sources=self.verified()
        for status in (403,404,429,302):
            with self.subTest(status=status):
                sources.net=Transport(self.root/str(status),budget=1,authorize=lambda:EmailVerifier(self.store).authorize('self',self.address))
                request=AsyncMock(return_value=(status,{'location':'https://example.org','retry-after':'60'},b'UNRELATED_PRIVATE_SENTINEL'))
                with patch('unincognito.net.check_public'),patch.object(sources.net,'_request',request),patch.dict('os.environ',{'HIBP_API_KEY':'0'*32}):
                    result=asyncio.run(sources.hibp())
                self.assertNotIn(result['state'],('absent','no_match','ok'));self.assertEqual(result['rows'],[])
                self.assertEqual(request.await_count,1)
                for path in (self.root/str(status)).rglob('*'):
                    if path.is_file():self.assertNotIn(b'UNRELATED_PRIVATE_SENTINEL',path.read_bytes())

    def test_raw_email_and_password_breach_endpoints_never_make_requests(self):
        transport=Transport(self.root/'cache')
        request=AsyncMock()
        with patch.object(transport,'_request',request):
            for url in ('https://api.pwnedpasswords.com/range/ABCDE','https://haveibeenpwned.com/api/v3/breachedAccount/owner%40example.org','https://haveibeenpwned.com/api/v3/breachedaccount/range/ABCDEF'):
                self.assertEqual(asyncio.run(transport.async_get(url,api=True)).state,'blocked')
        request.assert_not_awaited()

    def test_revocation_stops_cache_replay_as_well_as_network(self):
        sources=self.verified();sources.net.mode='offline';self.store.revoke('self')
        with self.assertRaises(PermissionError):asyncio.run(sources.hibp())
        self.assertEqual(sources.net.events,[])

    def test_gravatar_requires_hash_binding_and_keeps_one_source_family(self):
        sources=self.verified();sources.net.mode='offline'
        url='https://api.gravatar.com/v3/profiles/'+self.sha256
        profile=dict(hash=self.sha256,profile_url='https://gravatar.com/example',display_name='Synthetic',description='Synthetic bio',verified_accounts=[
            dict(service_label='Example',url='https://example.org/profile',is_hidden=False),
            dict(service_label='Duplicate',url='https://example.org/profile',is_hidden=False),
            dict(service_label='Hidden',url='https://example.net/private',is_hidden=True)])
        sources.net.put(Response(url,200,json.dumps(profile),{},now(),'ok'))
        result=asyncio.run(sources.gravatar());self.assertEqual(len(result['rows']),2)
        self.assertIn('not been fetched',result['rows'][1]['interpretation'])
        for invalid_hash in (None,'f'*64,12):
            sources.net.put(Response(url,200,json.dumps(dict(profile,hash=invalid_hash)),{},now(),'ok'))
            result=asyncio.run(sources.gravatar());self.assertEqual(result['state'],'malformed');self.assertEqual(result['rows'],[])

    def test_missing_key_is_unknown_and_does_not_fall_back(self):
        sources=self.verified()
        with patch.dict('os.environ',{},clear=True),patch('unincognito.net.check_public'),patch.object(sources.net,'_request',AsyncMock()) as request:
            result=asyncio.run(sources.hibp())
        self.assertEqual(result['state'],'unknown');request.assert_not_awaited()


class HibpAccountTests(unittest.TestCase):
    setUp = EmailSourcesTests.setUp
    verified = EmailSourcesTests.verified

    def account_source(self):
        source = self.verified()
        source.hibp_mode = 'account'
        source._hibp_key = '1234567890abcdef1234567890abcdef'
        return source

    def test_five_breach_objects_emit_projected_metadata_and_quotes(self):
        source = self.account_source()
        breaches = [dict(Name=f'Synthetic {index}', Title=f'Synthetic breach {index}',
                        Domain=domain, BreachDate='2026-01-01', DataClasses=['Email addresses', 'Names'],
                        Description='UNUSED_RESPONSE_SENTINEL')
                    for index, domain in enumerate(('github.com', 'reddit.com', 'example.org', 'example.net', ''))]
        request = AsyncMock(return_value=(200, {'content-type':'application/json'}, json.dumps(breaches).encode()))
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', request):
            result = asyncio.run(source.hibp())
        self.assertEqual(result['state'], 'ok')
        self.assertEqual(len(result['rows']), 5)
        first = result['rows'][0]
        self.assertEqual(first['site'], 'github.com')
        self.assertEqual(first['platform'], 'GitHub')
        self.assertEqual(first['breach_date'], '2026-01-01')
        self.assertEqual(first['data_classes'], ['Email addresses', 'Names'])
        self.assertEqual(first['source'], 'hibp')
        self.assertEqual(first['source_url'], 'https://haveibeenpwned.com/PwnedWebsites#Synthetic%200')
        self.assertEqual(first['quote'], 'Breach Synthetic breach 0 (2026-01-01) exposed Email addresses, Names')
        self.assertEqual(result['rows'][-1]['site'], 'Synthetic 4')
        self.assertIsNone(result['rows'][2]['platform'])
        args = request.call_args.args
        self.assertEqual(args[0], 'GET')
        self.assertEqual(args[1], 'https://haveibeenpwned.com/api/v3/breachedaccount/Owner%40example.org?truncateResponse=false')
        self.assertEqual(args[2]['hibp-api-key'], source._hibp_key)
        self.assertIn('User-Agent', args[2])
        for path in (self.root/'cache').rglob('*'):
            if path.is_file():
                self.assertNotIn(source._hibp_key.encode(), path.read_bytes())
                self.assertNotIn(b'UNUSED_RESPONSE_SENTINEL', path.read_bytes())
        self.assertNotIn(source._hibp_key, json.dumps(source.net.events + source.net.http_attempts))
        source.net.mode = 'offline'
        self.assertEqual(asyncio.run(source.hibp())['rows'], result['rows'])
        self.assertEqual(request.await_count, 1)

    def test_404_is_a_breach_result_and_does_not_claim_registration_absence(self):
        source = self.account_source()
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', AsyncMock(return_value=(404, {}, b''))):
            result = asyncio.run(source.hibp())
        self.assertEqual(result['state'], 'no_match')
        self.assertEqual(len(result['rows']), 1)
        self.assertIsNone(result['rows'][0]['site'])
        self.assertEqual(result['rows'][0]['classification'], 'not_in_breaches')
        self.assertEqual(result['rows'][0]['evidence'], 'HIBP returned 404')
        self.assertNotIn('not_registered', json.dumps(result))

    def test_missing_key_and_401_are_visible_results(self):
        source = self.account_source()
        source._hibp_key = None
        with patch.dict('os.environ', {}, clear=True), patch.object(source.net, '_request', AsyncMock()) as request:
            result = asyncio.run(source.hibp())
        request.assert_not_awaited()
        self.assertEqual(result['rows'][0]['classification'], 'hibp_key_missing')
        source._hibp_key = '1'*32
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', AsyncMock(return_value=(401, {}, b'INVALID_KEY_BODY'))):
            result = asyncio.run(source.hibp())
        self.assertEqual(result['rows'][0]['classification'], 'hibp_key_missing')
        self.assertNotIn('INVALID_KEY_BODY', json.dumps(result))

    def test_429_honors_retry_after_and_caps_at_three_retries(self):
        source = self.account_source()
        request = AsyncMock(return_value=(429, {'retry-after':'3'}, b'RATE_LIMIT_BODY'))
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', request), patch('unincognito.net.asyncio.sleep', AsyncMock()) as sleep:
            result = asyncio.run(source.hibp())
        self.assertEqual(request.await_count, 4)
        self.assertEqual(result['state'], 'rate_limited')
        self.assertEqual(result['rows'], [])
        backoffs = [call.args[0] for call in sleep.await_args_list if call.args[0] >= 3]
        self.assertEqual(backoffs, [3, 3, 4])
        self.assertEqual([row['status'] for row in source.net.http_attempts], [429]*4)

    def test_redirect_never_receives_key_and_revocation_prevents_replay(self):
        source = self.account_source()
        request = AsyncMock(return_value=(302, {'location':'https://example.org/leak'}, b''))
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', request):
            result = asyncio.run(source.hibp())
        self.assertEqual(result['state'], 'blocked')
        self.assertEqual(request.await_count, 1)
        self.store.revoke('self')
        with self.assertRaises(PermissionError):asyncio.run(source.hibp())

    def test_plain_transport_cannot_use_verified_account_entrypoint(self):
        net = Transport(self.root/'plain')
        with self.assertRaises(PermissionError):
            asyncio.run(net.async_hibp_account(self.address, hibp_account_projector, '1'*32))

    def test_bad_breach_shape_is_malformed_without_inventing_evidence(self):
        source = self.account_source()
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', AsyncMock(return_value=(200, {}, b'[{"Name":"Incomplete"}]'))):
            result = asyncio.run(source.hibp())
        self.assertEqual(result['state'], 'malformed')
        self.assertEqual(result['rows'], [])


class EmailEvidenceCommandTests(unittest.TestCase):
    setUp = EmailSourcesTests.setUp
    verified = EmailSourcesTests.verified

    def account_source(self):
        source = self.verified()
        source.hibp_mode = 'account'
        source._hibp_key = '1'*32
        return source

    def profile(self):
        return dict(hash=self.sha256, profile_url='https://gravatar.com/synthetic', display_name='Synthetic',
                    verified_accounts=[dict(service_label='GitHub', url='https://github.com/synthetic', is_hidden=False)])

    def breach(self):
        return dict(Name='Synthetic', Title='Synthetic breach', Domain='github.com',
                    BreachDate='2026-01-01', DataClasses=['Email addresses'])

    def test_both_channels_start_before_either_response_is_returned(self):
        source = self.account_source()
        started = set()
        async def exercise():
            both_started = asyncio.Event()
            async def request(method, url, headers, body, timeout):
                channel = 'hibp' if 'haveibeenpwned.com' in url else 'gravatar'
                started.add(channel)
                if len(started) == 2:both_started.set()
                await asyncio.wait_for(both_started.wait(), 2)
                payload = [self.breach()] if channel == 'hibp' else self.profile()
                return 200, {'content-type':'application/json'}, json.dumps(payload).encode()
            with patch('unincognito.net.check_public'), patch.object(source.net, '_request', request):
                return await source.run_site_evidence()
        result = asyncio.run(exercise())
        self.assertEqual(started, {'hibp', 'gravatar'})
        self.assertEqual(result['requests'], 2)
        self.assertEqual(len(result['http_attempts']), 2)
        github = next(row for row in result['site_table'] if row['site'] == 'github.com')
        self.assertEqual(github['sources'], ['gravatar', 'hibp'])
        self.assertEqual(github['confidence_tier'], 'high')
        self.assertEqual(github['registration_status'], 'unknown')
        self.assertEqual(len(github['evidence']), 2)

    def test_missing_hibp_key_does_not_prevent_public_profile_path(self):
        source = self.account_source()
        source._hibp_key = None
        request = AsyncMock(return_value=(200, {}, json.dumps(self.profile()).encode()))
        with patch.dict('os.environ', {}, clear=True), patch('unincognito.net.check_public'), patch.object(source.net, '_request', request):
            result = asyncio.run(source.run_site_evidence())
        self.assertEqual(request.await_count, 1)
        self.assertTrue(request.call_args.args[1].startswith('https://api.gravatar.com/'))
        hibp = next(row for row in result['channels'] if row['channel'] == 'hibp')
        self.assertEqual(hibp['rows'][0]['classification'], 'hibp_key_missing')
        self.assertEqual(len(result['site_table']), 2)
        self.assertTrue(all(row['registration_status'] == 'unknown' for row in result['site_table']))

    def test_repeated_rows_from_one_channel_never_inflate_confidence(self):
        row = dict(site='github.com', evidence_class='breach', source_url='https://haveibeenpwned.com/PwnedWebsites#Synthetic', quote='Synthetic breach')
        result = merge_email_site_evidence([dict(channel='hibp', rows=[row, row])])
        self.assertEqual(result[0]['confidence_tier'], 'medium')
        self.assertEqual(len(result[0]['evidence']), 1)

    def test_two_empty_results_make_no_negative_registration_claim(self):
        source = self.account_source()
        async def request(method, url, headers, body, timeout):
            return 404, {}, b'{"error":"Profile not found"}'
        with patch('unincognito.net.check_public'), patch.object(source.net, '_request', request):
            result = asyncio.run(source.run_site_evidence())
        self.assertEqual(result['site_table'], [])
        self.assertEqual(len(result['channels']), 2)
        self.assertNotIn('not_registered', json.dumps(result))

    def run_cli(self, address, out, cache, *extra):
        return subprocess.run([sys.executable, '-m', 'unincognito', '--data', str(self.root/'db'),
            'email-check', '--subject', 'self', '--email', address, '--mode', 'offline',
            '--cache', str(cache), '--out', str(out), *extra],
            env=dict(os.environ), capture_output=True, text=True, encoding='utf-8', timeout=30)

    def test_real_cli_replays_projected_receipts_and_prints_same_json_it_writes(self):
        source = self.account_source()
        url = ('https://haveibeenpwned.com/api/v3/breachedaccount/Owner%40example.org?truncateResponse=false'
               '#email-projection=' + self.sha256)
        source.net.put(Response(url, 200, hibp_account_projector(json.dumps([self.breach()])), {}, now(), 'ok', projection_type='hibp-account-breaches'))
        source.net.put(Response('https://api.gravatar.com/v3/profiles/'+self.sha256,
                               200, json.dumps(self.profile()), {}, now(), 'ok'))
        out = self.root/'evidence.json'
        completed = self.run_cli(self.address, out, self.root/'cache', '--hibp-key', '1234567890abcdef1234567890abcdef')
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result, json.loads(out.read_text(encoding='utf-8')))
        self.assertEqual(len(result['site_table']), 2)
        self.assertEqual(result['requests'], 0)
        self.assertNotIn('1234567890abcdef1234567890abcdef', out.read_text(encoding='utf-8'))

    def test_cli_refuses_unverified_mailbox_before_cache_and_output_creation(self):
        out = self.root/'must-not-exist.json'
        cache = self.root/'must-not-exist-cache'
        completed = self.run_cli('unverified@example.org', out, cache)
        self.assertEqual(completed.returncode, 2)
        self.assertIn('Delivered-code verification is required', completed.stderr)
        self.assertFalse(out.exists())
        self.assertFalse(cache.exists())
