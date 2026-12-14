import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from unincognito.connections import discord_connections
from unincognito.engine import Engine
from unincognito.model import Candidate, identity
from unincognito.net import Response, Transport, run_sync
from unincognito.providers import Page, Providers
from unincognito.store import Store


def response(url, data):
    return Response(url, 200, json.dumps(data), {'content-type':'application/json'}, '2026-01-01T00:00:00Z', 'ok')


class ConnectionRecordTests(unittest.TestCase):
    def test_stable_ids_deduplicate_without_collapsing_same_display_names(self):
        items = [dict(type='xbox',id='111',name='SameLabel',visibility=1,verified=True),
                 dict(type='xbox',id='222',name='SameLabel',visibility=1,verified=True)]
        r=response('https://discord.com/api/v10/users/@me/connections',items)
        records=discord_connections(items+[items[0]],r.url,'https://discord.com/users/123456789012345678',r)
        self.assertEqual(len(records),2)
        self.assertTrue(all(not c['target_url'] for c in records))
        self.assertTrue(all(c['identity_probability'] is None for c in records))
        self.assertEqual({c['account_id'] for c in records},{'111','222'})

    def test_channel_uses_id_instead_of_display_name_and_hidden_revoked_omitted(self):
        channel='UC'+'a'*22
        items=[dict(type='youtube',id=channel,name='An arbitrary display name',visibility=1,verified=True),
               dict(type='github',id='123',name='hidden',visibility=0,verified=True),
               dict(type='github',id='456',name='revoked',visibility=1,verified=True,revoked=True)]
        r=response('https://discord.com/api/v10/users/@me/connections',items)
        records=discord_connections(items,r.url,'source',r)
        self.assertEqual(len(records),1)
        self.assertEqual(records[0]['target_url'],'https://youtube.com/channel/'+channel)
        self.assertEqual(records[0]['source_hash'],r.body_hash)

    def test_steam_spotify_twitch_profile_identities(self):
        for url, expected in [('https://steamcommunity.com/profiles/76561198000000000','steam'),
                              ('https://open.spotify.com/user/test_alias','spotify'),
                              ('https://twitch.tv/test_alias','twitch'),
                              ('https://discord.com/users/123456789012345678','discord')]:
            self.assertEqual(identity(url)[0],expected)
        self.assertEqual(identity('https://open.spotify.com/track/abc')[0],'web')

    def test_mismatched_oauth_account_never_fetches_its_connections(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            with patch.object(net,'async_get',AsyncMock(return_value=response('https://discord.com/api/v10/users/@me',{'id':'999'}))) as get:
                page=run_sync(Providers(net).async_profile('https://discord.com/users/123456789012345678'))
            self.assertEqual(get.await_count,1)
            self.assertEqual(page.response.state,'unknown')
            self.assertEqual(page.connections,[])

    def test_offline_owner_connections_reach_graph_with_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            store=Store(directory/'db')
            account='123456789012345678'; seed='https://discord.com/users/'+account
            store.confirm('self',seed,{},True,True,seed_profiles=[seed])
            engine=Engine(store,'self',directory/'cache','offline',disabled=('handle','email','proof'))
            suffix='#account='+account
            engine.net.put(response('https://discord.com/api/v10/users/@me'+suffix,{'id':account,'username':'SourceAlias'}))
            engine.net.put(response('https://discord.com/api/v10/users/@me/connections'+suffix,[
                dict(type='github',id='98765',name='differentAlias',visibility=1,verified=True),
                dict(type='xbox',id='555',name='GameLabel',visibility=1,verified=False)]))
            engine.net.put(response('https://api.github.com/users/differentalias',{'login':'differentalias','type':'User'}))
            run=engine.run()
            target=next(n for n in run['graph']['nodes'] if n['platform']=='github')
            self.assertEqual(target['evidence'][0]['connection']['account_id'],'98765')
            self.assertTrue(target['evidence'][0]['connection']['provider_verified'])
            self.assertLess(target['score'],1)
            self.assertEqual(len(run['connections']),2)
            self.assertEqual(run['requests'],0)

    def test_public_ownership_link_yields_auditable_connection_record(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'db');store.confirm('self','Person',{},True,True)
            engine=Engine(store,'self',Path(directory)/'cache','offline')
            node=Candidate('https://person.example.org')
            r=response(node.url,{'sameAs':'https://twitch.tv/differentAlias'})
            engine.add_page_links(node,Page(node.url,r,links=[('https://twitch.tv/differentAlias','sameAs claim',True)]))
            records=engine.result()['connections']
            self.assertEqual(records[0]['relation'],'published_ownership_claim')
            self.assertIsNone(records[0]['provider_verified'])
            self.assertEqual(records[0]['identifier_kind'],'profile_url')

    def test_missing_token_is_blocked_auth_and_not_a_not_found_result(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{},clear=True):
            net=Transport(directory,'live')
            with patch('unincognito.net.check_public'), patch.object(net,'_request',AsyncMock()) as request:
                page=run_sync(Providers(net).async_profile('https://discord.com/users/123456789012345678'))
            request.assert_not_called()
            self.assertEqual(page.response.state,'blocked')
            self.assertIn('BLOCKED-AUTH',page.response.note)
            self.assertIn('DISCORD_OAUTH_TOKEN',page.response.note)

    def test_live_oauth_headers_are_endpoint_scoped_and_redirect_is_refused(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{'DISCORD_OAUTH_TOKEN':'synthetic-test-access-token'}):
            net=Transport(directory,'live')
            endpoint='https://discord.com/api/v10/users/@me#account=123456789012345678'
            with patch('unincognito.net.check_public'), patch.object(net,'_request',AsyncMock(return_value=(302,{'location':'https://example.org'},b''))) as request:
                result=run_sync(net.async_get(endpoint,api=True))
            self.assertEqual(request.await_count,1)
            self.assertEqual(request.call_args.args[2]['Authorization'],'Bearer synthetic-test-access-token')
            self.assertEqual(result.state,'blocked')
            self.assertNotIn('synthetic-test-access-token',json.dumps(net.events))
            self.assertTrue(all('synthetic-test-access-token' not in p.read_text(encoding='utf-8')
                                for p in Path(directory).rglob('*') if p.is_file()))

