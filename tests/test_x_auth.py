import asyncio
import json
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from unincognito.providers import Providers
from unincognito.net import Transport,Response

ENDPOINT='https://api.x.com/2/users/by/username/examplealias?user.fields=created_at,description,entities,protected,url,verified'


class XAuthTests(unittest.TestCase):
    def test_missing_token_refuses_before_http_and_records_auth_contract(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{},clear=True):
            net=Transport(folder,'live')
            with patch.object(net,'_request',AsyncMock()) as request:
                page=Providers(net).profile('https://x.com/examplealias')
            request.assert_not_awaited();self.assertEqual(net.http_attempts,[])
            self.assertEqual(page.response.state,'blocked')
            self.assertEqual(page.raw['registry_observation']['auth_required'],'bearer_token')
            self.assertIn('BLOCKED-AUTH',page.response.note)

    def test_token_is_sent_only_to_exact_user_endpoint_and_redirect_is_refused(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'X_BEARER_TOKEN':'SYNTHETIC-test-token'}):
            net=Transport(folder,'live')
            request=AsyncMock(return_value=(302,{'location':'https://example.org/leak'},b''))
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request):
                result=asyncio.run(net.async_get(ENDPOINT,api=True))
            self.assertEqual(result.state,'blocked');request.assert_awaited_once()
            self.assertEqual(request.call_args.args[2]['Authorization'],'Bearer SYNTHETIC-test-token')
            self.assertNotIn('SYNTHETIC-test-token',json.dumps(net.http_attempts))

    def test_synthetic_api_response_must_bind_username_and_never_falls_back_to_html(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            data={'data':{'id':'12345','username':'examplealias','name':'Example Adult','description':'Example bio'}}
            net.put(Response(ENDPOINT,200,json.dumps(data),{},'2026-01-01','ok'))
            self.assertEqual(Providers(net).profile('https://x.com/examplealias').name,'Example Adult')
            data['data']['username']='wrongalias';net.put(Response(ENDPOINT,200,json.dumps(data),{},'2026-01-01','ok'))
            self.assertEqual(Providers(net).profile('https://x.com/examplealias').response.state,'unknown')
