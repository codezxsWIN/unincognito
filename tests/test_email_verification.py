import json
import re
import smtplib
import tempfile
import unittest
from unittest.mock import patch,MagicMock
from unincognito.store import Store
from unincognito.email_verification import EmailVerifier,SmtpSettings,DeliveryError,normalize_email,deliver_code

ENV={'UNINCOGNITO_SMTP_HOST':'smtp.example.org','UNINCOGNITO_SMTP_FROM':'sender@example.org',
     'UNINCOGNITO_SMTP_USERNAME':'sender@example.org','UNINCOGNITO_SMTP_PASSWORD':'SYNTHETIC-test-password'}


class EmailVerificationTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.store=Store(self.folder.name)
        for id in ('self','other'):self.store.confirm(id,'Example Adult',{},True,True,self_owned=True)
        self.clock=[1000.0];self.verifier=EmailVerifier(self.store,clock=lambda:self.clock[0])
        self.environment=patch.dict('os.environ',ENV,clear=True);self.environment.start();self.addCleanup(self.environment.stop)
        self.smtp=patch('unincognito.email_verification.smtplib.SMTP_SSL');self.factory=self.smtp.start();self.addCleanup(self.smtp.stop)
        self.client=MagicMock();self.factory.return_value=self.client
        self.messages=[]
        def capture(message,**kwargs):self.messages.append(message);return {}
        self.client.send_message.side_effect=capture

    def issue(self,address='owner@example.org'):
        issued=self.verifier.issue('self',address,True)
        code=re.search(r'confirmation code is: ([0-9]{8})',self.messages[-1].get_content())[1]
        return issued,code

    def test_smtp_submission_does_not_unlock_until_delivered_code_is_entered(self):
        issued,code=self.issue()
        self.assertNotIn(code,json.dumps(issued))
        self.assertEqual(self.messages[0]['To'],'owner@example.org')
        self.client.login.assert_called_once_with('sender@example.org','SYNTHETIC-test-password')
        with self.assertRaises(PermissionError):self.verifier.authorize('self','owner@example.org')
        verified=self.verifier.verify('self',issued['challenge_id'],code)
        self.assertEqual(verified['state'],'verified')
        self.assertEqual(self.verifier.authorize('self','owner@example.org')['challenge_id'],issued['challenge_id'])
        self.assertEqual(self.verifier.list_verified('self')[0]['email'],'owner@example.org')
        with self.store.connect() as db:
            row=db.select('email_challenges',['code_hash','salt','delivery_status']).fetchone()
        self.assertEqual(len(row[0]),64);self.assertNotEqual(row[0],code)
        self.assertEqual(row[2],'verified')

    def test_wrong_codes_consume_persistent_attempts_and_lock_out_the_challenge(self):
        issued,code=self.issue()
        for _ in range(5):
            with self.assertRaises(PermissionError):self.verifier.verify('self',issued['challenge_id'],'invalid')
        with self.assertRaises(PermissionError):self.verifier.verify('self',issued['challenge_id'],code)
        with self.store.connect() as db:attempts,status=db.select('email_challenges',['attempts','delivery_status']).fetchone()
        self.assertEqual((attempts,status),(5,'locked'))
        with self.assertRaises(PermissionError):self.verifier.authorize('self','owner@example.org')

    def test_expired_superseded_and_replayed_codes_refuse(self):
        issued,code=self.issue();self.clock[0]+=601
        with self.assertRaisesRegex(PermissionError,'expired'):self.verifier.verify('self',issued['challenge_id'],code)
        newest,newcode=self.issue()
        self.clock[0]+=61
        final,finalcode=self.issue()
        with self.assertRaises(PermissionError):self.verifier.verify('self',newest['challenge_id'],newcode)
        self.verifier.verify('self',final['challenge_id'],finalcode)
        with self.assertRaises(PermissionError):self.verifier.verify('self',final['challenge_id'],finalcode)

    def test_verification_is_bound_to_subject_exact_mailbox_and_active_consent(self):
        issued,code=self.issue('Owner@example.org')
        with self.assertRaises(PermissionError):self.verifier.verify('other',issued['challenge_id'],code)
        self.verifier.verify('self',issued['challenge_id'],code)
        with self.assertRaises(PermissionError):self.verifier.authorize('self','owner@example.org')
        with self.assertRaises(PermissionError):self.verifier.authorize('other','Owner@example.org')
        self.store.revoke('self')
        with self.assertRaises(PermissionError):self.verifier.authorize('self','Owner@example.org')

    def test_new_consent_and_expired_ownership_grant_need_a_new_delivery(self):
        issued,code=self.issue();self.verifier.verify('self',issued['challenge_id'],code)
        self.clock[0]+=31*24*3600
        with self.assertRaises(PermissionError):self.verifier.authorize('self','owner@example.org')
        self.clock[0]=1100
        self.store.confirm('self','Example Adult',{'city':'Example City'},True,True,self_owned=True)
        with self.assertRaises(PermissionError):self.verifier.authorize('self','owner@example.org')

    def test_missing_self_or_email_confirmation_makes_no_smtp_connection(self):
        self.store.confirm('third-party','Example Adult',{},True,True)
        for subject,confirmed in (('self',False),('third-party',True)):
            with self.assertRaises(PermissionError):self.verifier.issue(subject,'owner@example.org',confirmed)
        self.factory.assert_not_called()

    def test_delivery_failure_is_not_a_verification_and_never_returns_private_diagnostics(self):
        self.client.send_message.side_effect=smtplib.SMTPException('SYNTHETIC-test-password and private SMTP diagnostics')
        with self.assertRaises(DeliveryError) as failed:self.verifier.issue('self','owner@example.org',True)
        self.assertNotIn('SYNTHETIC-test-password',str(failed.exception))
        with self.store.connect() as db:status=db.select('email_challenges',['delivery_status']).fetchone()[0]
        self.assertEqual(status,'failed')
        with self.assertRaises(PermissionError):self.verifier.authorize('self','owner@example.org')

    def test_resend_limits_apply_across_recipient_casing_and_subjects(self):
        self.issue()
        with self.assertRaises(ValueError):self.verifier.issue('other','OWNER@example.org',True)
        for _ in range(4):self.clock[0]+=61;self.issue()
        self.clock[0]+=61
        with self.assertRaises(ValueError):self.issue()
        self.assertEqual(len(self.messages),5)

    def test_tls_is_required_and_password_is_not_in_settings_repr(self):
        self.assertNotIn('SYNTHETIC-test-password',repr(SmtpSettings.from_environment()))
        with patch.dict('os.environ',{'UNINCOGNITO_SMTP_TLS':'none'}),self.assertRaises(DeliveryError):self.issue()
        with self.assertRaises(DeliveryError):deliver_code(SmtpSettings('smtp.example.org',25,'sender@example.org',tls='none'),'owner@example.org','12345678')
        self.factory.assert_not_called()

    def test_starttls_happens_before_authentication(self):
        smtp=MagicMock();smtp.send_message.return_value={}
        with patch.dict('os.environ',{'UNINCOGNITO_SMTP_TLS':'starttls'}),patch('unincognito.email_verification.smtplib.SMTP') as factory:
            factory.return_value=smtp
            self.verifier.issue('self','owner@example.org',True)
        methods=[call[0] for call in smtp.method_calls]
        self.assertLess(methods.index('starttls'),methods.index('login'))
        self.assertLess(methods.index('login'),methods.index('send_message'))

    def test_invalid_or_header_injected_addresses_are_refused_before_delivery(self):
        for address in ('Person <owner@example.org>','owner@example.org\r\nBcc: somebody@example.net','x..y@example.org','owner@-bad.example'):
            with self.subTest(address=address),self.assertRaises(ValueError):self.verifier.issue('self',address,True)
        self.factory.assert_not_called()
        self.assertEqual(normalize_email('Owner@EXAMPLE.ORG'),'Owner@example.org')
