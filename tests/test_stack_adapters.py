"""Synthetic API contracts; live canary acceptance is recorded separately."""
import asyncio,json,tempfile,unittest
from unittest.mock import AsyncMock,patch
from unincognito.net import Transport,Response
from unincognito.providers import Providers
from unincognito.platform_registry import platforms

class StackAdapterTests(unittest.TestCase):
    def profile(self,platform_id,payload,status=200):
        platform=next(p for p in platforms() if p.id==platform_id)
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');url=platform.profile_url.format(handle='123')
            state='ok' if status==200 else 'rate_limited' if status==429 else 'absent' if status in (404,410) else 'unknown' if status==400 else 'blocked'
            net.put(Response(platform.endpoint('123'),status,json.dumps(payload),{'content-type':'application/json'},'2026-11-17T00:00:00+00:00',state))
            page=Providers(net).profile(url)
            self.assertEqual(net.http_attempts,[])
            return page

    def user(self,**changes):
        user=dict(user_id=123,account_id=987,display_name='Synthetic &amp; Adult',
            link='https://stackoverflow.com/users/123/example',about_me='<p>My work <a href="https://github.com/ownedalias">code</a></p>',
            website_url='https://example.org',creation_date=123456)
        user.update(changes);return dict(items=[user],has_more=False)

    def associated(self,**changes):
        account=dict(account_id=123,user_id=456,site_name='Stack Overflow',site_url='https://stackoverflow.com',user_type='registered')
        account.update(changes);return dict(items=[account],has_more=False)

    def test_site_and_network_ids_are_distinct_and_only_published_associations_link(self):
        page=self.profile('stackoverflow',self.user())
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic & Adult')
        links={url:hard for url,_,hard in page.links}
        self.assertTrue(links['https://stackexchange.com/users/987'])
        self.assertNotIn('https://stackexchange.com/users/123',links)
        self.assertFalse(links['https://github.com/ownedalias']);self.assertFalse(links['https://example.org'])
        self.assertIn('"user_id": 123',page.raw['registry_observation']['quote'])
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_mismatched_ids_links_and_invalid_shapes_remain_unresolved(self):
        for payload in (self.user(user_id=456),self.user(user_id=True),self.user(link='https://stackoverflow.com/users/456/other'),
                dict(items=[],has_more=False),dict(items=[self.user()['items'][0]]*2,has_more=False)):
            with self.subTest(payload=payload):self.assertEqual(self.profile('stackoverflow',payload).response.state,'unknown')
        for payload in (dict(items=[],has_more='false'),self.user(about_me=[])):
            with self.subTest(payload=payload):self.assertEqual(self.profile('stackoverflow',payload).response.state,'malformed')

    def test_associations_use_each_site_user_id_and_keep_incomplete_coverage(self):
        payload=self.associated();payload['items'].append(dict(payload['items'][0]));payload['has_more']=True
        page=self.profile('stackexchange',payload)
        self.assertEqual(page.response.state,'ok');self.assertEqual(len(page.links),1)
        self.assertEqual(page.links[0][0],'https://stackoverflow.com/users/456')
        self.assertTrue(page.links[0][2]);self.assertTrue(page.raw['api_has_more'])
        self.assertIn('additional accounts were not fetched',page.response.note)
        local=self.profile('stackexchange',self.associated(site_url='https://ru.stackoverflow.com'))
        self.assertEqual(local.links[0][0],'https://ru.stackoverflow.com/users/456')

    def test_unrelated_network_ids_external_sites_and_excess_pages_are_rejected(self):
        for payload in (self.associated(account_id=456),self.associated(site_url='https://stackoverflow.com.evil.example'),
                self.associated(site_url='https://stackoverflow.com/users/999'),dict(items=[],has_more=False)):
            with self.subTest(payload=payload):self.assertEqual(self.profile('stackexchange',payload).response.state,'unknown')
        self.assertEqual(self.profile('stackexchange',dict(items=self.associated()['items']*101,has_more=False)).response.state,'malformed')
        self.assertEqual(self.profile('stackexchange',self.associated(user_id=True)).response.state,'malformed')

    def test_access_and_semantic_errors_do_not_become_not_found(self):
        for platform in ('stackoverflow','stackexchange'):
            for status,state in ((403,'blocked'),(429,'rate_limited')):
                with self.subTest(platform=platform,status=status):self.assertEqual(self.profile(platform,{},status).response.state,state)
            self.assertEqual(self.profile(platform,dict(error_id=502,error_name='throttle_violation')).response.state,'rate_limited')
            self.assertEqual(self.profile(platform,dict(error_id=400,error_name='bad_parameter')).response.state,'unknown')

    def test_http_400_api_errors_are_typed_and_keep_the_actual_http_status(self):
        for platform in ('stackoverflow','stackexchange'):
            for code,name,state in ((502,'throttle_violation','rate_limited'),(503,'temporarily_unavailable','unavailable'),
                    (401,'access_token_required','blocked'),(403,'access_denied','blocked'),(404,'no_method','unknown'),(400,'bad_parameter','unknown')):
                with self.subTest(platform=platform,code=code):
                    page=self.profile(platform,dict(error_id=code,error_name=name),400)
                    self.assertEqual(page.response.state,state);self.assertEqual(page.response.status,400)
                    self.assertIn(name,page.response.note)
            self.assertEqual(self.profile(platform,self.user(),400).response.state,'unknown')
            self.assertEqual(self.profile(platform,dict(error_id=True,error_name='bad_parameter'),400).response.state,'malformed')
            self.assertEqual(self.profile(platform,{},404).response.state,'unknown')

    def test_wire_backoff_survives_restart_and_offline_replay_does_not_extend_it(self):
        platform=next(p for p in platforms() if p.id=='stackoverflow')
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live',max_attempts=1)
            payload=self.user();payload['backoff']=30
            with patch('unincognito.net.check_public'),patch.object(net,'_request',AsyncMock(return_value=(200,{'content-type':'application/json'},json.dumps(payload).encode()))):
                page=Providers(net).profile(platform.profile_url.format(handle='123'))
            self.assertEqual(page.response.state,'ok')
            self.assertGreater(Transport(folder).cooldown_remaining('api.stackexchange.com'),20)
            with patch.object(net,'remember_cooldown') as remember:
                net.mode='offline';Providers(net).profile(platform.profile_url.format(handle='123'));remember.assert_not_called()
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live',max_attempts=1)
            payload=dict(error_id=502,error_name='throttle_violation',backoff=30)
            with patch('unincognito.net.check_public'),patch.object(net,'_request',AsyncMock(return_value=(400,{'content-type':'application/json'},json.dumps(payload).encode()))):
                page=Providers(net).profile(platform.profile_url.format(handle='123'))
            self.assertEqual((page.response.status,page.response.state),(400,'rate_limited'))
            self.assertGreater(Transport(folder).cooldown_remaining('api.stackexchange.com'),20)
            self.assertEqual(net.cached(platform.endpoint('123')).state,'rate_limited')
        for backoff in (-1,True,'30'):
            with self.subTest(backoff=backoff):
                payload=self.user();payload['backoff']=backoff
                self.assertEqual(self.profile('stackoverflow',payload).response.state,'malformed')
