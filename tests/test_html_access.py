import tempfile
import unittest
from unincognito.net import state_for,Transport,Response

class HtmlAccessTests(unittest.TestCase):
    def test_captcha_feature_flags_and_public_discussion_are_not_access_blocks(self):
        pages=['<title>Public profile</title><script>{"features":["octocaptcha_origin_optimization","swp_forms_disable_octocaptcha"]}</script><p>Student and developer</p>',
               '<title>How CAPTCHA works</title><article>Verify you are human is a familiar phrase. This article explains captcha.</article>']
        for body in pages:self.assertEqual(state_for(200,body,{'content-type':'text/html'}),'ok')

    def test_real_gate_titles_and_visible_challenge_forms_are_challenges(self):
        pages=['<title>Just a moment...</title><script>cf-chl-opt</script>',
               '<title>Client Challenge</title><p>JavaScript required.</p>',
               '<title>Verify you are human</title><p>Complete the captcha</p>',
               '<title>Security</title><form id="challenge-form">Complete the security check</form>']
        for body in pages:self.assertEqual(state_for(200,body,{'content-type':'text/html'}),'challenge')
        self.assertEqual(state_for(403,'Public profile',{'content-type':'text/html'}),'blocked')

    def test_old_false_positive_receipt_is_reclassified_without_new_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            net=Transport(directory,'offline')
            body='<title>Public profile</title><script>octocaptcha_feature</script><p>Developer</p>'
            net.put(Response('https://example.org/profile',200,body,{'content-type':'text/html'},'2026-01-01','blocked'))
            replay=net.cached('https://example.org/profile')
            self.assertEqual(replay.state,'ok')
            self.assertIn('no new request',replay.note)
            self.assertEqual(net.used,0)
