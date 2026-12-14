"""Synthetic Gravatar protocol contracts; mailbox verification is separate."""
import json,unittest
from unincognito.email_public import gravatar_observations
from unincognito.net import Response

HASH='a'*64
URL='https://api.gravatar.com/v3/profiles/'+HASH


class GravatarPublicTests(unittest.TestCase):
    def response(self,data,status=200,url=URL,resolved_url=''):
        state='ok' if status==200 else 'absent' if status in (404,410) else 'blocked' if status in (401,403) else 'rate_limited' if status==429 else 'unavailable'
        return Response(url,status,data if isinstance(data,str) else json.dumps(data),{},'2026-11-17T00:00:00+00:00',state,resolved_url=resolved_url)

    def test_known_public_profile_error_is_not_a_registration_conclusion(self):
        result=gravatar_observations(self.response({'error':'Profile not found'},404),HASH)
        self.assertEqual(result['state'],'no_match');self.assertEqual(result['rows'],[])
        self.assertIn('registration',result['note']);self.assertIn('hidden profiles',result['note'])
        for payload,status in (('<html>Not Found</html>',404),({'code':'disabled'},404),({'error':'Unknown route'},404),({'error':'Profile not found'},410)):
            with self.subTest(payload=payload,status=status):self.assertEqual(gravatar_observations(self.response(payload,status),HASH)['state'],'unknown')

    def test_response_url_redirect_and_primary_hash_must_bind(self):
        data=dict(hash=HASH,profile_url='https://gravatar.com/synthetic')
        for changes in (dict(url='https://example.org/v3/profiles/'+HASH),dict(resolved_url=URL+'?other=1')):
            with self.subTest(changes=changes):self.assertEqual(gravatar_observations(self.response(data,**changes),HASH)['state'],'unknown')
        for changes in (dict(hash='b'*64),dict(description=[]),dict(verified_accounts={})):
            with self.subTest(changes=changes):self.assertEqual(gravatar_observations(self.response(dict(data,**changes)),HASH)['state'],'malformed')
        self.assertEqual(gravatar_observations(self.response('not JSON'),HASH)['state'],'malformed')
        with self.assertRaises(ValueError):gravatar_observations(self.response(data),'invalid')

    def test_only_public_unique_links_are_returned_without_fetch_or_extra_support(self):
        account=dict(url='https://example.org/profile',is_hidden=False,service_label=['invalid label type'])
        data=dict(hash=HASH,profile_url='https://gravatar.com/synthetic',display_name='Synthetic',
                  verified_accounts=[account,dict(account),dict(url='https://example.org/private',is_hidden=True),
                                     dict(url='https://example.org/unspecified')])
        result=gravatar_observations(self.response(data),HASH)
        self.assertEqual(result['state'],'ok');self.assertEqual(len(result['rows']),2)
        self.assertEqual(result['rows'][1]['site'],'example.org')
        self.assertIn('One source family',result['rows'][1]['confidence'])
        self.assertIn('not been fetched',result['rows'][1]['interpretation'])

    def test_auth_rate_limit_and_service_failure_states_are_preserved(self):
        for status,state in ((401,'blocked'),(403,'blocked'),(429,'rate_limited'),(503,'unavailable')):
            with self.subTest(status=status):
                response=self.response({'error':'Unavailable'},status)
                result=gravatar_observations(response,HASH)
                self.assertEqual(result['state'],state);self.assertEqual(result['rows'],[])
                self.assertEqual(response.status,status)
