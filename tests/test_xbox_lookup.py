import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from unincognito.net import Transport, Response, run_sync
from unincognito.xbox import ENDPOINT, valid_xuid, resolve_xbox
from unincognito.providers import Providers
from unincognito.model import digest


def receipt(data, state='ok', status=200):
    return Response(ENDPOINT,status,json.dumps(data),{'content-type':'application/json'},'2026-01-01T00:00:00Z',state)


class XboxLookupTests(unittest.TestCase):
    def resolve(self, data, state='ok', status=200):
        net=type('Net',(),{'async_post_json':AsyncMock(return_value=receipt(data,state,status))})()
        result=run_sync(resolve_xbox(net,{'service':'xbox','account_id':'12345','display_name':'OriginalName','target_url':''}))
        return result,net

    def test_exact_xuid_gamertag_and_source_receipt_are_preserved(self):
        result,net=self.resolve({'profileUsers':[{'id':'12345','settings':[{'id':'Gamertag','value':'CurrentName'}]}]})
        net.async_post_json.assert_awaited_once_with(ENDPOINT,{'userIds':['12345'],'settings':['Gamertag']})
        self.assertEqual(result['resolution_status'],'resolved')
        self.assertEqual(result['display_name'],'OriginalName')
        self.assertEqual([f['value'] for f in result['lookup_facts']],['12345','CurrentName'])
        self.assertTrue(all(f['source_hash']==result['lookup_source_hash'] for f in result['lookup_facts']))
        self.assertEqual(result['target_url'],'')

    def test_missing_foreign_and_duplicate_profiles_do_not_imply_absence(self):
        for profiles in ([],[{'id':'999','settings':[]}],[{'id':'12345','settings':[]},{'id':'12345','settings':[]}]):
            result,_=self.resolve({'profileUsers':profiles})
            self.assertEqual(result['resolution_status'],'unknown')
            self.assertEqual(result['lookup_facts'],[])

    def test_conflicting_gamertags_and_malformed_data_remain_unknown(self):
        result,_=self.resolve({'profileUsers':[{'id':'12345','settings':[{'id':'Gamertag','value':'One'},{'id':'Gamertag','value':'Two'}]}]})
        self.assertEqual(result['resolution_status'],'unknown')
        self.assertEqual(result['lookup_facts'],[])
        result,_=self.resolve({'error':'bad payload'})
        self.assertEqual(result['resolution_status'],'malformed')

    def test_authorization_denials_and_rate_limits_are_retained(self):
        for status,state in ((401,'blocked'),(403,'blocked'),(429,'rate_limited')):
            result,_=self.resolve({'error':'unavailable'},state,status)
            self.assertEqual(result['resolution_status'],state)
            self.assertEqual(result['lookup_facts'],[])
        result,_=self.resolve({'error':'endpoint unavailable'},'absent',404)
        self.assertEqual(result['resolution_status'],'unknown')

    def test_xuid_limits_and_bad_identifier_make_no_request(self):
        self.assertTrue(valid_xuid('18446744073709551615'))
        for value in ('0','-1','18446744073709551616','A Gamertag',12345):
            net=type('Net',(),{'async_post_json':AsyncMock()})()
            result=run_sync(resolve_xbox(net,{'account_id':value}))
            self.assertEqual(result['resolution_status'],'invalid_identifier')
            net.async_post_json.assert_not_called()

    def test_missing_authorization_is_not_found_or_network(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{},clear=True):
            net=Transport(directory,'live')
            with patch.object(net,'_request',AsyncMock()) as request:
                result=run_sync(resolve_xbox(net,{'account_id':'12345'}))
            request.assert_not_called()
            self.assertEqual(result['resolution_status'],'unknown')
            self.assertIn('XBOX_AUTHORIZATION',result['resolution'])

    def test_authorization_scope_contract_and_redirect_refusal(self):
        token='XBL3.0 x=synthetic-user;synthetic-test-token'
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{'XBOX_AUTHORIZATION':token}):
            net=Transport(directory,'live')
            with patch('unincognito.net.check_public'), patch.object(net,'_request',AsyncMock(return_value=(302,{'location':'https://example.org'},b''))) as request:
                result=run_sync(resolve_xbox(net,{'account_id':'12345'}))
            self.assertEqual(request.await_count,1)
            headers=request.call_args.args[2]
            self.assertEqual(headers['Authorization'],token)
            self.assertEqual(headers['x-xbl-contract-version'],'2')
            self.assertEqual(result['resolution_status'],'blocked')
            self.assertTrue(all(token not in p.read_text(encoding='utf-8') for p in Path(directory).rglob('*') if p.is_file()))

    def test_discord_connection_enrichment_keeps_original_id_and_name(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline');owner='123456789012345678';suffix='#account='+owner
            net.put(Response('https://discord.com/api/v10/users/@me'+suffix,200,json.dumps({'id':owner,'username':'Owner'}),{},'2026-01-01T00:00:00Z','ok'))
            net.put(Response('https://discord.com/api/v10/users/@me/connections'+suffix,200,json.dumps([
                {'type':'xbox','id':'12345','name':'OriginalName','verified':True,'visibility':1}]),{},'2026-01-01T00:00:00Z','ok'))
            payload={'userIds':['12345'],'settings':['Gamertag']}
            body=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
            r=receipt({'profileUsers':[{'id':'12345','settings':[{'id':'Gamertag','value':'CurrentName'}]}]})
            r.url=ENDPOINT+'#request-sha256='+digest(body);r.request_body=body.decode();net.put(r)
            page=Providers(net).profile('https://discord.com/users/'+owner)
            record=page.connections[0]
            self.assertEqual(record['resolution_status'],'resolved')
            self.assertEqual(record['account_id'],'12345')
            self.assertEqual(record['display_name'],'OriginalName')
            self.assertTrue(record['provider_verified'])
            self.assertEqual(net.used,0)

