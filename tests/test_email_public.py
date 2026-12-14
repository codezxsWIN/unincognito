"""Synthetic protocol tests. These are not live-mail or recorded-fixture proof."""
import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from urllib.parse import urlencode,quote
from unincognito.email_public import hkp_uids,keyserver_observations,mailbox_quote,rdap_projection,RdapEmailTransport
from unincognito.email_sources import EmailSources
from unincognito.email_verification import EmailVerifier
from unincognito.net import Response,Transport,search_url
from unincognito.store import Store

STAMP='2026-01-01T00:00:00+00:00'
ADDRESS='Owner@example.org'


class EmailPublicParserTests(unittest.TestCase):
    def keyserver_response(self,body,status=200,state='ok',url=None):
        endpoint='https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':ADDRESS})
        return Response(url or endpoint,status,body,{'content-type':'text/plain'},STAMP,state)

    def test_keyserver_negative_is_exact_source_and_mailbox_scoped(self):
        body='No key found for email address '+ADDRESS
        response=self.keyserver_response(body,404,'absent')
        result=keyserver_observations(response,ADDRESS)
        self.assertEqual(result['state'],'no_match');self.assertEqual(result['rows'],[])
        self.assertIn('other keyservers',result['note']);self.assertIn('No account-registration',result['note'])
        self.assertEqual((response.status,response.state,response.body),(404,'absent',body))
        for body in ('Not Found','<html>404</html>','No key found for email address owner@example.org'):
            with self.subTest(body=body):
                self.assertEqual(keyserver_observations(self.keyserver_response(body,404,'absent'),ADDRESS)['state'],'unknown')
        self.assertEqual(keyserver_observations(self.keyserver_response(body,410,'absent'),ADDRESS)['state'],'unknown')

    def test_keyserver_refuses_wrong_redirect_query_and_malformed_url(self):
        endpoint=self.keyserver_response('').url
        for url in (endpoint.replace('https:','http:'),endpoint.replace('keys.openpgp.org','other.example.org'),
                endpoint.replace('op=index','op=get'),endpoint.replace('options=mr','options=html'),
                endpoint.replace('Owner%40','owner%40'),endpoint+'&search=other%40example.org',
                endpoint.replace('keys.openpgp.org','keys.openpgp.org:444'),
                endpoint.replace('keys.openpgp.org','name@keys.openpgp.org'),'https://[invalid'):
            with self.subTest(url=url):
                response=self.keyserver_response('info:1:0\n');response.resolved_url=url
                self.assertEqual(keyserver_observations(response,ADDRESS)['state'],'unknown')

    def test_keyserver_access_failures_keep_their_state(self):
        for status,state in ((403,'blocked'),(429,'rate_limited'),(503,'unavailable')):
            with self.subTest(status=status):
                result=keyserver_observations(self.keyserver_response('No key found for email address '+ADDRESS,status,state),ADDRESS)
                self.assertEqual(result['state'],state);self.assertEqual(result['rows'],[])

    def test_keyserver_valid_index_distinguishes_uid_mismatch_from_empty_index(self):
        body='info:1:1\npub:'+'A'*40+':1:3072:100::\nuid:'+quote('Example <'+ADDRESS+'>',safe='')+':100::\n'
        result=keyserver_observations(self.keyserver_response(body),ADDRESS)
        self.assertEqual(result['state'],'ok');self.assertEqual(len(result['rows']),1)
        self.assertEqual(result['rows'][0]['quote'],body.splitlines()[2])
        wrong=body.replace('Owner%40','other%40')
        self.assertEqual(keyserver_observations(self.keyserver_response(wrong),ADDRESS)['state'],'unknown')
        self.assertEqual(keyserver_observations(self.keyserver_response('info:1:0\n'),ADDRESS)['state'],'no_match')
        response=self.keyserver_response(body);response.fetched_at='invalid'
        self.assertEqual(keyserver_observations(response,ADDRESS)['state'],'malformed')
        self.assertEqual(keyserver_observations(self.keyserver_response('<html>error</html>'),ADDRESS)['state'],'malformed')

    def test_hkp_index_matches_exact_mailbox_and_extracts_uid_without_querying_other_addresses(self):
        uid='Example Adult <Owner@example.org> (backup@example.net)'
        body='info:1:1\npub:'+'A'*40+':1:3072:100::\nuid:'+quote(uid,safe='')+':100::\n'
        rows=hkp_uids(body,ADDRESS,200)
        self.assertEqual(rows[0]['real_name'],'Example Adult')
        self.assertEqual(rows[0]['related_emails'],['Owner@example.org','backup@example.net'])
        self.assertEqual(rows[0]['evidence_class'],'public mention')
        self.assertEqual(hkp_uids(body,'owner@example.org',200),[])

    def test_hkp_flags_are_retained_without_claiming_independent_signature_verification(self):
        body='pub:'+'A'*40+':1:3072:100::r\nuid:'+quote('Example <Owner@example.org>',safe='')+':100::\n'
        row=hkp_uids(body,ADDRESS,200)[0]
        self.assertEqual(row['key_status'],'revoked_disabled_or_expired')
        self.assertIn('not independently verified',row['interpretation'])

    def test_hkp_malformed_counts_and_percent_encoding_are_not_absence(self):
        for body in ('<html>login</html>','info:1:2\npub:'+'A'*40,'info:7:0','uid:Owner%40example.org','pub:'+'A'*40+'\nuid:%XXOwner%40example.org'):
            with self.subTest(body=body),self.assertRaises(ValueError):hkp_uids(body,ADDRESS,200)
        self.assertEqual(hkp_uids('info:1:0\n',ADDRESS,200),[])

    def test_public_html_excludes_script_strings_and_detects_mailto_fields(self):
        self.assertEqual(mailbox_quote('<script>Owner@example.org</script>','text/html',ADDRESS),'')
        self.assertIn(ADDRESS,mailbox_quote('<a href="mailto:Owner%40example.org">Email me</a>','text/html',ADDRESS))
        self.assertEqual(mailbox_quote('owner@example.org','text/plain',ADDRESS),'')
        self.assertEqual(mailbox_quote('Owner@example.org','application/json',ADDRESS),'')

    def test_rdap_projection_discards_unrelated_contacts_and_rechecks_saved_binding(self):
        data={'ldhName':'example.org','entities':[{'roles':['registrant'],'vcardArray':['vcard',[
            ['email',{},'text','Owner@example.org'],['email',{},'text','UNRELATED@example.net'],['adr',{},'text','PRIVATE_ADDRESS_SENTINEL']]]}]}
        result=rdap_projection(data,ADDRESS,'example.org')
        self.assertEqual(result['matches'],[{'email':ADDRESS,'roles':['registrant']}])
        self.assertNotIn('UNRELATED',json.dumps(result));self.assertNotIn('PRIVATE_ADDRESS',json.dumps(result))
        with self.assertRaises(ValueError):rdap_projection(result,'owner@example.org','example.org')
        with self.assertRaises(ValueError):rdap_projection(data,ADDRESS,'other.example.org')

    def test_forged_preprojected_payload_does_not_bypass_contact_filtering(self):
        data={'projection_type':'rdap-email-match','domain':'example.org','email_sha256':hashlib.sha256(ADDRESS.encode()).hexdigest(),
            'matches':[{'email':ADDRESS,'roles':['registrant','PRIVATE_ROLE_SENTINEL'],'address':'PRIVATE_ADDRESS_SENTINEL'}],
            'contact':'PRIVATE_CONTACT_SENTINEL','truncated':False}
        result=rdap_projection(data,ADDRESS,'example.org')
        self.assertNotIn('PRIVATE_',json.dumps(result))
        data['matches'][0]['email']='UNRELATED@example.net'
        with self.assertRaises(ValueError):rdap_projection(data,ADDRESS,'example.org')

    def test_rdap_redirect_receipts_never_save_full_contact_bodies(self):
        with tempfile.TemporaryDirectory() as folder:
            data={'ldhName':'example.org','entities':[{'roles':['registrant'],'vcardArray':['vcard',[
                ['email',{},'text',ADDRESS],['tel',{},'text','PRIVATE_PHONE_SENTINEL'],['email',{},'text','UNRELATED@example.net']]]}]}
            net=RdapEmailTransport(folder,'live',budget=3,address=ADDRESS,domain='example.org')
            request=AsyncMock(side_effect=[(302,{'location':'https://registry.example.org/rdap/domain/example.org'},b''),
                (200,{'content-type':'application/rdap+json'},json.dumps(data).encode())])
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request):
                response=asyncio.run(net.async_get('https://rdap.org/domain/example.org',api=True))
            self.assertEqual(response.state,'ok');self.assertEqual(response.projection_type,'rdap-email-match')
            self.assertEqual(request.await_count,2)
            for path in Path(folder).rglob('*'):
                if path.is_file():
                    self.assertNotIn(b'PRIVATE_PHONE_SENTINEL',path.read_bytes());self.assertNotIn(b'UNRELATED@example.net',path.read_bytes())
            net.mode='offline';self.assertEqual(asyncio.run(net.async_get('https://rdap.org/domain/example.org',api=True)).state,'ok')


class EmailPublicChannelTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup);self.root=Path(self.folder.name)
        self.store=Store(self.root/'db');self.store.confirm('self','Synthetic protocol adult',{},True,True,self_owned=True)
        with patch.dict('os.environ',{'UNINCOGNITO_SMTP_HOST':'smtp.example.org','UNINCOGNITO_SMTP_FROM':'sender@example.org'}),patch('unincognito.email_verification.deliver_code') as delivery:
            issued=EmailVerifier(self.store).issue('self',ADDRESS,True);code=delivery.call_args.args[2]
        EmailVerifier(self.store).verify('self',issued['challenge_id'],code)
        self.sources=EmailSources(self.store,'self',ADDRESS,self.root/'cache','offline')

    def put(self,url,data,status=200,mime='application/json'):
        self.sources.net.put(Response(url,status,data if isinstance(data,str) else json.dumps(data),{'content-type':mime},STAMP,
            'ok' if status==200 else 'absent' if status==404 else 'blocked'))

    def test_commit_rows_require_literal_email_and_valid_published_commit_url(self):
        endpoint='https://api.github.com/search/commits?'+urlencode({'q':'author-email:"'+ADDRESS+'"','per_page':20})
        item={'commit':{'author':{'email':ADDRESS,'name':'Synthetic'}},'html_url':'https://github.com/example/repo/commit/'+'a'*40,
            'author':{'login':'account','html_url':'https://github.com/account'},'repository':{'html_url':'https://github.com/example/repo','full_name':'example/repo'}}
        wrong=dict(item,commit={'author':{'email':'owner@example.org'}})
        self.put(endpoint,{'items':[wrong,item,item],'total_count':3,'incomplete_results':False})
        result=asyncio.run(self.sources.commits())
        self.assertEqual(len(result['rows']),1);self.assertIn('spoofed',result['rows'][0]['interpretation'])
        self.assertEqual(result['rows'][0]['profile_url'],'https://github.com/account')

    def test_incomplete_commit_search_never_claims_no_match(self):
        endpoint='https://api.github.com/search/commits?'+urlencode({'q':'author-email:"'+ADDRESS+'"','per_page':20})
        self.put(endpoint,{'items':[],'total_count':100,'incomplete_results':True})
        self.assertEqual(asyncio.run(self.sources.commits())['state'],'partial')

    def test_keyserver_uses_documented_index_and_preserves_revoked_state(self):
        endpoint='https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':ADDRESS})
        body='info:1:1\npub:'+'A'*40+':1:3072:100::r\nuid:'+quote('Example <'+ADDRESS+'>',safe='')+':100::\n'
        self.put(endpoint,body,mime='text/plain');result=asyncio.run(self.sources.keyserver())
        self.assertEqual(result['rows'][0]['key_status'],'revoked_disabled_or_expired');self.assertEqual(self.sources.net.used,0)

    def test_keyserver_channel_preserves_404_receipt_with_scoped_negative_result(self):
        endpoint='https://keys.openpgp.org/pks/lookup?'+urlencode({'op':'index','options':'mr','search':ADDRESS})
        body='No key found for email address '+ADDRESS
        self.put(endpoint,body,status=404,mime='text/plain')
        result=asyncio.run(self.sources.keyserver())
        self.assertEqual(result['state'],'no_match');self.assertEqual(result['rows'],[])
        self.assertEqual(result['source_url'],endpoint)
        self.assertEqual(result['body_hash'],hashlib.sha256(body.encode()).hexdigest())
        self.assertEqual(self.sources.net.cached(endpoint).status,404)
        self.assertEqual(self.sources.net.http_attempts,[])

    def test_unverified_index_snippet_is_not_promoted_to_public_mention(self):
        query='"'+ADDRESS+'"';url='https://example.org/about'
        self.put(search_url(query),{'web':{'results':[{'url':url,'title':ADDRESS,'description':ADDRESS}]}})
        self.put(url,'No literal mailbox remains on this page.',mime='text/plain')
        result=asyncio.run(self.sources.public_mentions())
        self.assertEqual(result['rows'],[]);self.assertEqual(result['state'],'unknown')

    def test_direct_page_quote_and_hash_are_retained_separately_from_search(self):
        query='"'+ADDRESS+'"';url='https://example.org/about'
        self.put(search_url(query),{'web':{'results':[{'url':url,'title':'Contact','description':ADDRESS}]}})
        self.put(url,'Public contact: '+ADDRESS,mime='text/plain')
        result=asyncio.run(self.sources.public_mentions());row=result['rows'][0]
        self.assertEqual(row['source_url'],url);self.assertIn(ADDRESS,row['quote'])
        self.assertEqual(row['body_hash'],hashlib.sha256(('Public contact: '+ADDRESS).encode()).hexdigest())

    def test_mailbox_provider_domain_is_not_assumed_owned_and_explicit_domains_need_confirmation(self):
        self.assertEqual(asyncio.run(self.sources.whois())['state'],'not_requested')
        with patch('unincognito.email_sources.Transport') as transport:
            with self.assertRaises(PermissionError):EmailSources(self.store,'self',ADDRESS,self.root/'new','offline',domains=['example.org'])
            transport.assert_not_called()
            with self.assertRaises(ValueError):EmailSources(self.store,'self',ADDRESS,self.root/'new','offline',domains=['https://example.org'],confirm_own_domains=True)
            transport.assert_not_called()

    def test_revocation_refuses_new_channel_before_cache_replay(self):
        self.store.revoke('self')
        for operation in (self.sources.keyserver,self.sources.commits,self.sources.public_mentions):
            with self.subTest(operation=operation),self.assertRaises(PermissionError):asyncio.run(operation())
