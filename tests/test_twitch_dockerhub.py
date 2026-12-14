"""Synthetic API contracts; no claim of live Twitch authentication."""
import asyncio,json,tempfile,unittest
from unittest.mock import AsyncMock,patch
from unincognito.net import Response,Transport
from unincognito.providers import Providers

TW='https://twitch.tv/syntheticuser'
TW_API='https://api.twitch.tv/helix/users?login=syntheticuser'
DH='https://hub.docker.com/u/syntheticuser'
DH_API='https://hub.docker.com/v2/users/syntheticuser/'
USER={'id':'1234567','login':'syntheticuser','display_name':'Synthetic Adult','description':'Own https://example.org/about','created_at':'2020-01-01T00:00:00Z'}

class TwitchDockerHubTests(unittest.TestCase):
    def page(self,url,endpoint,payload,status=200):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            net.put(Response(endpoint,status,json.dumps(payload),{'content-type':'application/json'},'2026-01-01T00:00:00Z',{200:'ok',401:'blocked',403:'blocked',429:'rate_limited',404:'absent',410:'absent'}[status]))
            page=Providers(net).profile(url);self.assertEqual(net.http_attempts,[])
            return page

    def test_twitch_positive_fields_are_bound_and_private_email_is_not_extracted(self):
        page=self.page(TW,TW_API,{'data':[dict(USER,email='private@example.org',view_count=999)]})
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertIn('"login": "syntheticuser"',page.raw['account_quote'])
        self.assertNotIn('private@example.org',page.raw['account_quote']);self.assertNotIn('view_count',page.raw['account_quote'])
        self.assertEqual(page.links,[('https://example.org/about','https://example.org/about',False)])

    def test_twitch_empty_array_is_not_proof_of_absence(self):
        page=self.page(TW,TW_API,{'data':[]})
        self.assertEqual(page.response.state,'unknown');self.assertIn('suspended',page.response.note)

    def test_twitch_api_route_errors_do_not_establish_account_absence(self):
        for status in (404,410):
            with self.subTest(status=status):self.assertEqual(self.page(TW,TW_API,{'error':'Route unavailable'},status).response.state,'unknown')

    def test_twitch_mismatched_ambiguous_and_malformed_responses_are_unresolved(self):
        for payload in ({'data':[dict(USER,login='otheruser')]},{'data':[USER,USER]},{'data':[dict(USER,id=123)]},{'data':[dict(USER,description=[])]},{},[]):
            with self.subTest(payload=payload):
                page=self.page(TW,TW_API,payload);self.assertNotEqual(page.response.state,'ok');self.assertFalse(page.name)

    def test_twitch_requires_both_credentials_before_dns_even_with_live_cached_success(self):
        for token,client in (('',''),('SYNTHETIC-token',''),('','SYNTHETICclient')):
            with self.subTest(token_present=bool(token),client_present=bool(client)),tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'TWITCH_ACCESS_TOKEN':token,'TWITCH_CLIENT_ID':client}):
                net=Transport(folder,'live');net.put(Response(TW_API,200,json.dumps({'data':[USER]}),{},'2099-01-01T00:00:00Z','ok'))
                with patch('unincognito.net.check_public') as dns,patch.object(net,'_request',AsyncMock()) as request:page=Providers(net).profile(TW)
                dns.assert_not_called();request.assert_not_awaited();self.assertEqual(net.http_attempts,[])
                self.assertEqual(page.response.state,'blocked');self.assertIn('BLOCKED-AUTH',page.response.note)

    def test_twitch_credentials_are_scoped_and_authenticated_redirects_refused(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'TWITCH_ACCESS_TOKEN':'SYNTHETIC-token','TWITCH_CLIENT_ID':'SYNTHETICclient'}):
            net=Transport(folder,'live');request=AsyncMock(return_value=(302,{'location':'https://example.org/leak'},b''))
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request):response=asyncio.run(net.async_get(TW_API,api=True))
            self.assertEqual(response.state,'blocked');request.assert_awaited_once()
            self.assertEqual(request.call_args.args[2]['Client-Id'],'SYNTHETICclient')
            self.assertEqual(request.call_args.args[2]['Authorization'],'Bearer SYNTHETIC-token')
            self.assertNotIn('SYNTHETIC-token',json.dumps(net.http_attempts))
            other=AsyncMock(return_value=(200,{},b'{}'))
            with patch('unincognito.net.check_public'),patch.object(net,'_request',other):asyncio.run(net.async_get('https://api.twitch.tv/helix/other',api=True))
            self.assertNotIn('Authorization',other.call_args.args[2]);self.assertNotIn('Client-Id',other.call_args.args[2])

    def test_dockerhub_binds_user_and_only_extracts_public_fields(self):
        user={'id':'abc','username':'syntheticuser','type':'User','full_name':'Synthetic Adult','company':'Example','profile_url':'https://example.org/about','gravatar_email':'private@example.org'}
        page=self.page(DH,DH_API,user)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertNotIn('gravatar_email',page.raw['account_quote']);self.assertNotIn('private@example.org',json.dumps(page.facts))
        self.assertEqual(page.links[0][0],'https://example.org/about')
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_dockerhub_org_wrong_username_and_malformed_json_shapes_are_not_users(self):
        for user in ({'username':'syntheticuser','type':'Org'},{'username':'otheruser','type':'User'},[],{}):
            with self.subTest(user=user):self.assertNotEqual(self.page(DH,DH_API,user).response.state,'ok')

    def test_both_adapters_keep_access_and_rate_errors_distinct_from_absence(self):
        for url,endpoint in ((TW,TW_API),(DH,DH_API)):
            for status in (401,403,429):
                with self.subTest(url=url,status=status):
                    page=self.page(url,endpoint,{'error':'Synthetic failure'},status)
                    self.assertNotEqual(page.response.state,'absent');self.assertFalse(page.name);self.assertFalse(page.links)
