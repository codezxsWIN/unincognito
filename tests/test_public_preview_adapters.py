"""Synthetic HTML shapes; live acceptance is measured separately, never inferred."""
import tempfile
import unittest
from unincognito.net import Response,Transport
from unincognito.providers import Providers

TG='https://t.me/syntheticuser'
BC='https://syntheticartist.bandcamp.com/'
TELEGRAM='''<html><meta property="al:ios:url" content="tg://resolve?domain=syntheticuser">
<meta property="al:android:url" content="tg://resolve?domain=syntheticuser">
<div class="tgme_page_title"><span>Synthetic Adult</span></div>
<div class="tgme_page_extra">@syntheticuser</div>
<div class="tgme_page_description">Own blog https://example.org/about</div>
<footer><a href="https://example.org/navigation">Platform navigation</a></footer></html>'''
BANDCAMP='''<html><link rel="canonical" href="https://syntheticartist.bandcamp.com/">
<meta property="og:url" content="https://syntheticartist.bandcamp.com/">
<meta property="og:title" content="Synthetic Artist">
<meta property="og:description" content="Synthetic public storefront description">
<link rel="me" href="https://example.org/artist">
<footer><a href="https://example.org/navigation">Platform navigation</a></footer></html>'''


class PublicPreviewTests(unittest.TestCase):
    def page(self,url,body,status=200,resolved=None):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            state={200:'ok',403:'blocked',429:'rate_limited',404:'absent'}[status]
            response=Response(url,status,body,{'content-type':'text/html'},'2026-01-01T00:00:00+00:00',state,resolved_url=resolved or url)
            net.put(response)
            page=Providers(net).profile(url)
            self.assertEqual(net.http_attempts,[])
            self.assertEqual(page.raw['registry_observation']['body_hash'],response.body_hash)
            return page

    def test_telegram_binds_actual_fields_and_excludes_platform_navigation(self):
        page=self.page(TG,TELEGRAM)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')
        self.assertEqual(page.raw['reusable_handle'],'syntheticuser')
        self.assertIn('"username": "@syntheticuser"',page.raw['account_quote'])
        self.assertEqual(page.links,[('https://example.org/about','https://example.org/about',False)])
        self.assertTrue(page.facts);self.assertFalse(page.raw['registry_observation']['identity_claim'])

    def test_telegram_contact_placeholder_is_not_a_profile(self):
        for title in ('@syntheticuser','Contact @syntheticuser','Telegram: Contact @syntheticuser','Telegram'):
            with self.subTest(title=title):
                page=self.page(TG,TELEGRAM.replace('Synthetic Adult',title))
                self.assertEqual(page.response.state,'unknown');self.assertFalse(page.name);self.assertFalse(page.links)

    def test_telegram_requires_consistent_app_links(self):
        for body in (TELEGRAM.replace('tg://resolve?domain=syntheticuser','tg://resolve?domain=otheruser'),
                     TELEGRAM.replace('al:android:url','unrelated').replace('al:ios:url','unrelated'),
                     TELEGRAM.replace('al:android:url" content="tg://resolve?domain=syntheticuser','al:android:url" content="https://example.org')):
            with self.subTest(body=body):self.assertEqual(self.page(TG,body).response.state,'unknown')

    def test_telegram_username_mismatch_and_channel_preview_are_unresolved(self):
        for extra in ('@otheruser','123 subscribers','5 members'):
            with self.subTest(extra=extra):self.assertEqual(self.page(TG,TELEGRAM.replace('@syntheticuser',extra)).response.state,'unknown')

    def test_telegram_duplicate_fields_and_script_only_title_are_rejected(self):
        self.assertEqual(self.page(TG,TELEGRAM+'<div class="tgme_page_title">Other</div>').response.state,'unknown')
        self.assertEqual(self.page(TG,TELEGRAM.replace('<span>Synthetic Adult</span>','<script>Synthetic Adult</script>')).response.state,'unknown')

    def test_telegram_repeated_nonbinding_metadata_does_not_reject_a_bound_preview(self):
        repeated='<meta name="description" content="First"><meta name="description" content="Second">'
        self.assertEqual(self.page(TG,TELEGRAM+repeated).response.state,'ok')
        self.assertEqual(self.page(TG,TELEGRAM+'<meta property="al:ios:url" content="tg://resolve?domain=otheruser">').response.state,'unknown')

    def test_telegram_redirect_to_another_user_is_not_bound(self):
        self.assertEqual(self.page(TG,TELEGRAM,resolved='https://t.me/otheruser').response.state,'unknown')

    def test_telegram_username_case_does_not_change_account_binding(self):
        page=self.page('https://t.me/SyntheticUser',TELEGRAM)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Adult')

    def test_bandcamp_storefront_binding_quote_and_explicit_links(self):
        page=self.page(BC,BANDCAMP)
        self.assertEqual(page.response.state,'ok');self.assertEqual(page.name,'Synthetic Artist')
        self.assertIn('artist_storefront',page.raw['account_quote'])
        self.assertEqual({link[0] for link in page.links},{'https://example.org/artist'})
        self.assertTrue(page.facts)

    def test_bandcamp_signup_redirect_is_not_a_profile_or_fan_absence(self):
        page=self.page(BC,'<title>Sign up</title>',resolved='https://bandcamp.com/signup?new_domain=syntheticartist')
        self.assertEqual(page.response.state,'unknown');self.assertIn('fan-account',page.response.note)
        self.assertEqual(page.response.status,200);self.assertFalse(page.name);self.assertFalse(page.links)

    def test_bandcamp_mismatched_metadata_and_generic_landing_page_are_unresolved(self):
        for body in (BANDCAMP.replace('syntheticartist.bandcamp.com','otherartist.bandcamp.com'),
                     BANDCAMP.replace('Synthetic Artist','Bandcamp'),'<html><title>Bandcamp</title></html>'):
            with self.subTest(body=body):self.assertEqual(self.page(BC,body).response.state,'unknown')

    def test_both_adapters_preserve_real_http_error_states(self):
        for url in (TG,BC):
            for status,expected in ((403,'blocked'),(429,'rate_limited'),(404,'absent')):
                with self.subTest(url=url,status=status):
                    page=self.page(url,'HTTP failure',status)
                    self.assertEqual(page.response.state,expected);self.assertFalse(page.name);self.assertFalse(page.links)
