"""Synthetic stable-ID parsing/auth tests; no live account-ID acceptance claim."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from urllib.parse import quote
from unincognito.net import Transport,Response
from unincognito.platform_registry import identify_profile,platforms
from unincognito.providers import Providers
from unincognito.registry_adapters import bitbucket_identifier

ID='12345678-1234-4234-8234-123456789abc'
BB='{'+ID+'}'
BB_URL='https://api.bitbucket.org/2.0/users/'+quote(BB,safe='')
VIMEO='https://vimeo.com/user1234567'
VIMEO_API='https://api.vimeo.com/users/1234567?fields=uri,name,bio,link,created_time'


class StableUserAdapterTests(unittest.TestCase):
    def profile(self,url,endpoint,data,status=200):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state='ok' if status==200 else 'blocked' if status in (401,403) else 'rate_limited' if status==429 else 'absent'
            net.put(Response(endpoint,status,json.dumps(data),{'content-type':'application/json'},'2026-01-01T00:00:00+00:00',state))
            page=Providers(net).profile(url)
            self.assertEqual(net.http_attempts,[])
            return page

    def test_registry_requires_stable_identifiers_and_rejects_vimeo_video_routes(self):
        for platform_id in ('bitbucket','vimeo'):
            platform=next(p for p in platforms() if p.id==platform_id)
            self.assertIsNone(platform.target('akshaydamle'))
            self.assertEqual(platform.options['identifier_kind'],'service_id')
        self.assertEqual(identify_profile(BB_URL)[0].id,'bitbucket')
        self.assertEqual(identify_profile(VIMEO)[1],'1234567')
        self.assertEqual(identify_profile('https://api.vimeo.com/users/1234567')[1],'1234567')
        self.assertIsNone(identify_profile('https://vimeo.com/1234567'))
        self.assertIsNone(identify_profile('https://vimeo.com/arbitraryname'))

    def test_bitbucket_uuid_binds_returned_user_and_quotes_published_fields(self):
        data={'type':'user','uuid':BB.upper(),'display_name':'Synthetic Adult','nickname':'non-unique','website':'https://example.org','location':'Example City'}
        page=self.profile(BB_URL,'https://api.bitbucket.org/2.0/users/'+quote(BB,safe=''),data)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertIn('"uuid":',page.raw['account_quote']);self.assertEqual(page.links[0][0],'https://example.org')
        self.assertNotIn('reusable_handle',page.raw)
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_bitbucket_atlassian_id_requires_its_own_returned_binding(self):
        account_id='557058:'+ID;url='https://api.bitbucket.org/2.0/users/'+quote(account_id,safe='')
        data={'type':'user','uuid':BB,'account_id':account_id,'display_name':'Synthetic Adult'}
        self.assertEqual(self.profile(url,url,data).response.state,'ok')
        self.assertEqual(self.profile(url,url,dict(data,account_id='557058:87654321-1234-4234-8234-123456789abc')).response.state,'unknown')
        self.assertEqual(self.profile(url,url,{'type':'workspace','uuid':BB,'account_id':account_id}).response.state,'unknown')

    def test_bitbucket_nickname_is_not_an_api_identifier(self):
        self.assertIsNone(bitbucket_identifier('akshaydamle'))
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live')
            with patch('unincognito.net.check_public') as dns,patch.object(net,'_request',AsyncMock()) as request:
                page=Providers(net).profile('https://api.bitbucket.org/2.0/users/nonunique')
            dns.assert_not_called();request.assert_not_awaited();self.assertEqual(net.used,0)
            self.assertEqual(page.response.state,'unknown');self.assertIn('BLOCKED-IDENTIFIER',page.response.note)

    def test_bitbucket_legacy_slug_404_is_not_user_account_absence(self):
        url='https://bitbucket.org/akshaydamle'
        page=self.profile(url,url,{'error':'Recorded URL not found'},404)
        self.assertEqual(page.response.status,404);self.assertEqual(page.response.state,'unknown')
        self.assertIn('not a unique user ID',page.response.note);self.assertFalse(page.name)

    def test_vimeo_missing_token_refuses_before_dns_even_with_a_cached_live_result(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'VIMEO_ACCESS_TOKEN':''}):
            net=Transport(folder,'live')
            net.put(Response(VIMEO_API,200,'{"uri":"/users/1234567","name":"Synthetic Adult"}',{},'2099-01-01T00:00:00+00:00','ok'))
            with patch('unincognito.net.check_public') as dns,patch.object(net,'_request',AsyncMock()) as request:page=Providers(net).profile(VIMEO)
            dns.assert_not_called();request.assert_not_awaited();self.assertEqual(net.http_attempts,[])
            self.assertEqual(page.response.state,'blocked');self.assertIn('BLOCKED-AUTH',page.response.note)
            self.assertEqual(page.raw['registry_observation']['auth_required'],'bearer_token')

    def test_vimeo_positive_shape_binds_user_uri_and_preserves_quotes(self):
        data={'uri':'/users/1234567','name':'Synthetic Adult','bio':'Public https://example.org/about','link':'https://vimeo.com/syntheticvanity','created_time':'2020-01-01T00:00:00Z'}
        page=self.profile(VIMEO,VIMEO_API,data)
        self.assertEqual(page.response.state,'ok');self.assertIn('"uri": "/users/1234567"',page.raw['account_quote'])
        self.assertIn('https://vimeo.com/syntheticvanity',{link[0] for link in page.links})
        self.assertEqual(self.profile(VIMEO,VIMEO_API,dict(data,uri='/videos/1234567')).response.state,'unknown')
        self.assertEqual(self.profile(VIMEO,VIMEO_API,[]).response.state,'malformed')

    def test_vimeo_auth_header_is_scoped_and_authenticated_redirects_are_refused(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'VIMEO_ACCESS_TOKEN':'SYNTHETIC-vimeo-token'}):
            net=Transport(folder,'live');request=AsyncMock(return_value=(302,{'location':'https://example.org/leak'},b''))
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request):response=asyncio.run(net.async_get(VIMEO_API,api=True))
            request.assert_awaited_once();self.assertEqual(response.state,'blocked')
            self.assertEqual(request.call_args.args[2]['Authorization'],'Bearer SYNTHETIC-vimeo-token')
            self.assertNotIn('SYNTHETIC-vimeo-token',json.dumps(net.http_attempts))
            other=AsyncMock(return_value=(200,{},b'{}'))
            with patch('unincognito.net.check_public'),patch.object(net,'_request',other):asyncio.run(net.async_get('https://api.vimeo.com/not-a-user-endpoint',api=True))
            self.assertNotIn('Authorization',other.call_args.args[2])

    def test_api_access_failures_are_never_absent_accounts(self):
        for status in (401,403,429):
            with self.subTest(status=status):
                bb=self.profile(BB_URL,BB_URL,{'error':'Synthetic access failure'},status)
                vimeo=self.profile(VIMEO,VIMEO_API,{'error':'Synthetic access failure'},status)
                self.assertNotEqual(bb.response.state,'absent');self.assertNotEqual(vimeo.response.state,'absent')
                self.assertFalse(bb.name);self.assertFalse(vimeo.name)
