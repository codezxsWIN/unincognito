"""Synthetic positive/ambiguity cases for six direct API adapters.

Recorded error replay and live protocol checks are separate acceptance evidence.
"""
import json
import tempfile
import unittest
from unincognito.net import Transport,Response
from unincognito.platform_registry import platforms
from unincognito.providers import Providers


class DirectJsonAdapterTests(unittest.TestCase):
    def profile(self,platform_id,handle,data,status=200,cached_state=None):
        platform=next(item for item in platforms() if item.id==platform_id)
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state=cached_state or ('ok' if status==200 else 'blocked' if status in (401,403) else 'rate_limited' if status==429 else 'unavailable')
            net.put(Response(platform.endpoint(handle),status,json.dumps(data),{'content-type':'application/json'},'2026-01-01T00:00:00+00:00',state))
            page=Providers(net).profile(platform.target(handle))
            self.assertEqual(net.http_attempts,[])
            return page

    def test_devto_fields_drive_links_and_typed_social_aliases(self):
        page=self.profile('devto','example',{'username':'example','name':'Example Adult','summary':'Read https://example.org/about',
            'github_username':'code-alias','twitter_username':'bad/alias','website_url':'https://example.org','id':31})
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Example Adult')
        links={link[0] for link in page.links}
        self.assertIn('https://github.com/code-alias',links);self.assertFalse(any('x.com' in link for link in links))
        self.assertIn('"username": "example"',page.raw['account_quote'])
        self.assertEqual(page.facts[0]['source_hash'],page.response.body_hash)

    def test_hackernews_html_about_links_are_extracted_from_bound_user_only(self):
        page=self.profile('hackernews','CaseAlias',{'id':'CaseAlias','about':'My <a href="https://github.com/code-alias">profile</a> &amp; projects', 'created':123,'karma':4})
        self.assertEqual(page.response.state,'ok');self.assertIn('& projects',page.text)
        self.assertEqual(page.links[0][0],'https://github.com/code-alias');self.assertFalse(page.links[0][2])
        self.assertIn('href=',page.links[0][1]);self.assertIn('"karma": 4',page.raw['account_quote'])
        wrong=self.profile('hackernews','CaseAlias',{'id':'casealias'})
        self.assertEqual(wrong.response.state,'unknown')
        empty=self.profile('hackernews','CaseAlias',None)
        self.assertEqual(empty.response.state,'unknown')
        self.assertEqual(empty.response.status,200)
        self.assertIn('without public activity',empty.response.note)
        self.assertEqual(empty.links,[])

    def test_hackernews_null_reparses_older_cached_verdict_without_changing_receipt(self):
        for state in ('ok','absent','unknown'):
            with self.subTest(state=state):
                page=self.profile('hackernews','CaseAlias',None,cached_state=state)
                self.assertEqual(page.response.state,'unknown');self.assertEqual(page.response.body,'null')
                self.assertEqual(page.response.status,200);self.assertIn('existence is unresolved',page.response.note)

    def test_chess_self_reference_requires_a_matching_player_url(self):
        page=self.profile('chess','Example',{'username':'example','name':'Example Adult','player_id':123,'joined':456,'url':'https://chess.com/member/example'})
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.links[0][0],'https://chess.com/member/example')
        spoof=self.profile('chess','example',{'username':'example','url':'https://other.example/pretend'})
        self.assertEqual(spoof.links,[])

    def test_rubygems_public_contact_does_not_manufacture_a_profile_link(self):
        page=self.profile('rubygems','example',{'id':7,'handle':'example','email':'public@example.org'})
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.emails,['public@example.org'])
        self.assertEqual(page.links,[]);self.assertIn('"id": 7',page.raw['account_quote'])
        self.assertEqual(self.profile('rubygems','example',{'handle':'example','email':'not a mailbox'}).emails,[])

    def test_bluesky_handles_and_published_website_have_separate_binding(self):
        data={'did':'did:plc:synthetic','handle':'example.bsky.social','displayName':'Example Adult','description':'Public description','website':'https://example.org'}
        page=self.profile('bluesky','example',data)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.raw['reusable_handle'],'example.bsky.social')
        self.assertEqual(page.links,[('https://example.org','{"website": "https://example.org"}',True)])
        self.assertEqual(self.profile('bluesky','example',dict(data,handle='other.bsky.social')).response.state,'unknown')

    def test_hackernews_and_bluesky_probe_formats_keep_raw_identifiers(self):
        hn=next(item for item in platforms() if item.id=='hackernews')
        sky=next(item for item in platforms() if item.id=='bluesky')
        self.assertEqual(hn.endpoint('Example-1'),'https://hacker-news.firebaseio.com/v0/user/Example-1.json')
        self.assertIsNone(hn.target('example.name'))
        self.assertIsNone(hn.target('@example'))
        self.assertEqual(sky.endpoint('example'),'https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor=example.bsky.social')
        self.assertEqual(sky.endpoint('example.code'),'https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor=example.code')
        for invalid in ('_example','example_.com','-example','example..com'):
            self.assertIsNone(sky.target(invalid))
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            net.put(Response(sky.endpoint('example.code'),400,
                '{"error":"InvalidRequest","message":"Profile not found"}',{},'2026-01-01T00:00:00+00:00','unknown'))
            page=Providers(net).profile(sky.target('example.code'))
            self.assertEqual((page.response.status,page.response.state),(400,'absent'))
            self.assertIn('Profile not found',page.response.note)
            self.assertEqual(net.http_attempts,[])

    def test_gravatar_bound_profile_keeps_only_visible_account_links(self):
        data={'profile_url':'https://gravatar.com/example','display_name':'Example Adult','description':'Public bio',
            'verified_accounts':[{'url':'https://github.com/code-alias','is_hidden':False},
                {'url':'https://github.com/HIDDEN-SENTINEL','is_hidden':True},{'url':'javascript:alert(1)','is_hidden':False}]}
        page=self.profile('gravatar','example',data)
        self.assertEqual(page.response.state,'ok');self.assertIn('https://github.com/code-alias',{link[0] for link in page.links})
        self.assertNotIn('HIDDEN-SENTINEL',json.dumps(page.links));self.assertNotIn('javascript:',json.dumps(page.links))
        self.assertEqual(self.profile('gravatar','example',dict(data,user_login='other')).response.state,'unknown')

    def test_each_direct_adapter_preserves_access_errors_and_rejects_wrong_shapes(self):
        for platform_id,handle in [('devto','example'),('hackernews','example'),('chess','example'),('rubygems','example'),('bluesky','example'),('gravatar','example')]:
            for status,state in [(403,'blocked'),(429,'rate_limited'),(503,'unavailable')]:
                with self.subTest(platform=platform_id,status=status):
                    page=self.profile(platform_id,handle,{'error':'Synthetic access failure'},status)
                    self.assertEqual(page.response.state,state);self.assertFalse(page.name);self.assertEqual(page.links,[])
            with self.subTest(platform=platform_id,shape='array'):
                self.assertEqual(self.profile(platform_id,handle,[]).response.state,'malformed')
