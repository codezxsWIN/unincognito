import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
from unincognito.net import Response
from unincognito.model import Candidate
from unincognito.engine import Engine
from unincognito.store import Store


class OwnershipTests(unittest.TestCase):
    def test_live_public_email_can_be_searched_without_inventing_mailbox_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            store.confirm('mine','Example Adult',{},True,True,seed_profiles=['https://github.com/examplealias'],self_owned=True)
            engine=Engine(store,'mine',Path(directory)/'cache','live')
            source=Response('https://github.com/examplealias',200,'public@example.org',{},'2026-11-15','ok')
            node=Candidate(source.url)
            with patch.object(engine.providers,'async_search',AsyncMock(return_value=(source,[]))) as search,patch.object(engine.providers,'async_profile',AsyncMock()) as profiles:
                from unincognito.net import run_sync
                run_sync(engine.async_pivot_email('public@example.org',node,source,'public@example.org'))
            search.assert_awaited_once_with('"public@example.org"');profiles.assert_not_awaited()
            self.assertTrue(any('does not prove mailbox ownership' in note for note in engine.notes))
            from unincognito.email_verification import EmailVerifier
            with self.assertRaises(PermissionError):EmailVerifier(store).authorize('mine','public@example.org')
    def test_consented_adult_can_start_public_engine_without_claiming_operator_ownership(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            store.confirm('other','Example Adult',{'occupation':'Student','college':'Example College'},True,True)
            with patch('unincognito.engine.Transport') as transport:
                engine=Engine(store,'other',Path(directory)/'cache','live')
            transport.assert_called_once()
            self.assertFalse(engine.subject['operator_is_subject'])
            self.assertFalse(engine.review_only)

    def test_explicit_self_confirmation_records_and_unlocks_only_that_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            for id in ('mine','other'):store.confirm(id,'Example Adult',{},True,True)
            original=store.subject('mine')['consent_sha256']
            with self.assertRaises(PermissionError):store.confirm_ownership('mine',False)
            record=store.confirm_ownership('mine',True)
            self.assertTrue(record['operator_is_subject']);self.assertTrue(record['ownership_confirmed_at'])
            self.assertEqual(record['consent_sha256'],original)
            self.assertEqual(len(record['ownership_sha256']),64)
            self.assertEqual(store.authorize('mine','live')['id'],'mine')
            self.assertFalse(store.authorize('other','live')['operator_is_subject'])

    def test_self_owned_intake_requires_literal_true_and_revocation_still_applies(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            store.confirm('mine','Example Adult',{},True,True,self_owned=True)
            self.assertTrue(store.authorize('mine','live')['operator_is_subject'])
            store.confirm('string','Example Adult',{},True,True,self_owned='true')
            self.assertFalse(store.authorize('string','live')['operator_is_subject'])
            store.revoke('mine')
            with self.assertRaises(PermissionError):store.authorize('mine','live')
            with self.assertRaises(PermissionError):store.confirm_ownership('mine',True)

    def test_consented_legacy_record_can_authorize_public_scan_but_not_mailbox_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory);store.confirm('legacy','Example Adult',{},True,True)
            self.assertEqual(store.authorize('legacy','offline')['id'],'legacy')
            self.assertEqual(store.authorize('legacy','live')['id'],'legacy')
            from unincognito.email_verification import EmailVerifier
            with self.assertRaises(PermissionError):EmailVerifier(store).issue('legacy','person@example.org',True)
