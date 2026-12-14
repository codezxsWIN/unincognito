"""Discord OAuth contract tests; positive responses here are synthetic."""
import asyncio
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from unincognito.net import Transport,Response
from unincognito.providers import Providers
from unincognito.platform_registry import identify_profile

ID='123456789012345678'
PROFILE='https://discord.com/users/'+ID
ME='https://discord.com/api/v10/users/@me#account='+ID


class DiscordAuthTests(unittest.TestCase):
    def test_registry_matches_owner_connections_oauth_contract(self):
        platform,_=identify_profile(PROFILE)
        self.assertEqual(platform.auth_required,'oauth2_user_token')
        self.assertEqual(platform.probe_endpoint,'https://discord.com/api/v10/users/@me')
        self.assertIn('identify and connections',platform.auth_requirement)

    def test_missing_or_invalid_token_blocks_before_dns_and_http(self):
        for token in ('','Bot synthetic-token','x\r\nAuthorization: injected'):
            with self.subTest(token=token),tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'DISCORD_OAUTH_TOKEN':token}):
                net=Transport(folder,'live')
                with patch('unincognito.net.check_public') as dns,patch.object(net,'_request',AsyncMock()) as request:
                    page=Providers(net).profile(PROFILE)
                dns.assert_not_called();request.assert_not_awaited()
                self.assertEqual(page.response.state,'blocked');self.assertIn('BLOCKED-AUTH',page.response.note)
                self.assertEqual(page.raw['registry_observation']['auth_required'],'oauth2_user_token')
                self.assertEqual(net.http_attempts,[])

    def test_synthetic_oauth_redirect_refused_without_forwarding_token(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'DISCORD_OAUTH_TOKEN':'SYNTHETIC-oauth-token'}):
            net=Transport(folder,'live')
            request=AsyncMock(return_value=(302,{'location':'https://example.org/leak'},b''))
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request):
                response=asyncio.run(net.async_get(ME,api=True))
            self.assertEqual(response.state,'blocked');request.assert_awaited_once()
            self.assertEqual(request.call_args.args[2]['Authorization'],'Bearer SYNTHETIC-oauth-token')

    def test_offline_receipt_keeps_account_binding_without_requiring_live_secret(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{},clear=True):
            net=Transport(folder,'offline')
            net.put(Response(ME,200,'{"id":"'+ID+'","username":"synthetic-owner"}',{},'2026-01-01','ok'))
            net.put(Response('https://discord.com/api/v10/users/@me/connections#account='+ID,200,'[]',{},'2026-01-01','ok'))
            self.assertEqual(Providers(net).profile(PROFILE).name,'synthetic-owner')
            net.put(Response(ME,200,'{"id":"999999999999999999"}',{},'2026-01-01','ok'))
            self.assertEqual(Providers(net).profile(PROFILE).response.state,'unknown')
