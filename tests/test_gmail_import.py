"""Local synthetic mailbox fixtures exercise real stdlib MIME/mbox parsing."""
from contextlib import closing
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import mailbox
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from unincognito.gmail_import import BODY_LIMIT, classify_message, extract_sites, identify_site, import_mailbox, parse_mbox

FIXTURE = Path(__file__).parent / 'fixtures/gmail-five.mbox'
ADDRESS = 'cohort@example.org'


class GmailParserTests(unittest.TestCase):
    def test_five_message_fixture_extracts_fields_and_filters_other_recipient(self):
        rows = list(parse_mbox(FIXTURE, ADDRESS))
        self.assertEqual(len(rows), 4)
        self.assertEqual(set(rows[0]), {'from_addr','from_domain','to_addr','subject','date_iso','body_excerpt'})
        self.assertEqual(rows[0]['from_addr'], 'accounts@github.com')
        self.assertEqual(rows[0]['from_domain'], 'github.com')
        self.assertTrue(all(row['to_addr'] == ADDRESS for row in rows))
        self.assertEqual(rows[0]['subject'], 'Welcome to GitHub')
        self.assertEqual(rows[0]['date_iso'], '2026-01-01T09:00:00+00:00')
        self.assertEqual(rows[1]['date_iso'], '2026-01-02T10:00:00+00:00')
        self.assertIn('Thanks for signing up', rows[0]['body_excerpt'])

    def test_no_recipient_filter_keeps_all_five_messages(self):
        self.assertEqual(len(list(parse_mbox(FIXTURE))), 5)

    def test_plain_text_alternative_is_used_and_html_is_not_parsed(self):
        row = list(parse_mbox(FIXTURE, ADDRESS))[3]
        self.assertIn('You received a mention', row['body_excerpt'])
        self.assertNotIn('HTML-ONLY', row['body_excerpt'])

    def test_directory_merges_mbox_files_and_ignores_other_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            factory = lambda stream: BytesParser(policy=policy.default).parse(stream)
            with closing(mailbox.mbox(str(FIXTURE), factory=factory, create=False)) as source:
                messages=list(source)
            for name, subset in (('part1.mbox',messages[:2]),('part2.MBOX',messages[2:])):
                with closing(mailbox.mbox(str(root/name))) as box:
                    for message in subset:box.add(message)
            (root/'ignore.txt').write_text('not mail')
            self.assertEqual(len(list(parse_mbox(root, ADDRESS))), 4)

    def test_body_is_bounded_and_text_attachments_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'bounded.mbox'
            message=EmailMessage();message['From']='sender@example.org';message['To']=ADDRESS
            message['Subject']='Large message';message.set_content('x'*10000)
            message.add_attachment('verify your private attachment',subtype='plain',filename='private.txt')
            with closing(mailbox.mbox(str(path))) as box:box.add(message)
            row=next(parse_mbox(path, ADDRESS))
            self.assertEqual(len(row['body_excerpt'].encode()),BODY_LIMIT)
            self.assertNotIn('private attachment',row['body_excerpt'])
            self.assertIsNone(row['date_iso'])

    def test_input_is_not_modified(self):
        before=FIXTURE.read_bytes()
        list(parse_mbox(FIXTURE, ADDRESS.upper()))
        self.assertEqual(FIXTURE.read_bytes(),before)


class GmailSiteTests(unittest.TestCase):
    def test_fixture_yields_four_sites_with_registry_platform_names(self):
        sites = extract_sites(parse_mbox(FIXTURE, ADDRESS))
        self.assertEqual(len(sites), 4)
        self.assertEqual({row['site']: row['platform'] for row in sites}, {
            'github.com': 'GitHub', 'reddit.com': 'Reddit',
            'discord.com': 'Discord public user', 'example.net': None,
        })

    def test_transactional_subdomains_and_common_registered_suffixes(self):
        for prefix in ('mail', 'email', 'notifications', 'no-reply', 'accounts'):
            with self.subTest(prefix=prefix):
                self.assertEqual(identify_site(f'sender@{prefix}.reddit.com'),
                                 {'site': 'reddit.com', 'platform': 'Reddit'})
        self.assertEqual(identify_site('sender@mail.service.co.uk'),
                         {'site': 'service.co.uk', 'platform': None})

    def test_same_site_retains_each_message_as_additional_evidence(self):
        messages = list(parse_mbox(FIXTURE, ADDRESS))
        messages.append(dict(messages[0], from_addr='updates@notifications.github.com'))
        sites = extract_sites(messages)
        self.assertEqual(len(sites), 4)
        github = next(row for row in sites if row['site'] == 'github.com')
        self.assertEqual(len(github['messages']), 2)

    def test_platform_lookalike_domain_is_not_tagged(self):
        self.assertIsNone(identify_site('sender@github.com.attacker.invalid')['platform'])
        self.assertIsNone(identify_site('sender@notgithub.com')['platform'])


class GmailClassificationTests(unittest.TestCase):
    def setUp(self):
        self.messages = list(parse_mbox(FIXTURE, ADDRESS))

    def test_registration_confirmation(self):
        row = classify_message(self.messages[0])
        self.assertEqual(row, {
            'site': 'github.com', 'platform': 'GitHub',
            'classification': 'registration_confirmation', 'subject': 'Welcome to GitHub',
            'date_iso': '2026-01-01T09:00:00+00:00', 'from_addr': 'accounts@github.com',
            'confidence_tier': 'high',
        })

    def test_password_reset(self):
        row = classify_message(self.messages[1])
        self.assertEqual(row['classification'], 'password_reset')
        self.assertEqual(row['confidence_tier'], 'high')

    def test_marketing_newsletter(self):
        row = classify_message(self.messages[2])
        self.assertEqual(row['classification'], 'marketing')
        self.assertEqual(row['confidence_tier'], 'low')

    def test_activity_notification_outranks_unsubscribe_footer(self):
        row = classify_message(self.messages[3])
        self.assertEqual(row['classification'], 'account_notification')
        self.assertEqual(row['confidence_tier'], 'medium')

    def test_unknown_message_and_non_matching_substrings(self):
        row = classify_message(dict(self.messages[0], subject='Our passwordless offering', body_excerpt='Hello.'))
        self.assertEqual(row['classification'], 'unknown')
        self.assertEqual(row['confidence_tier'], 'minimal')

    def test_all_registration_phrases_in_plain_body(self):
        for phrase in ('welcome to', 'confirm your', 'verify your', 'thanks for signing up',
                       'account created', 'activate your', 'complete your registration'):
            with self.subTest(phrase=phrase):
                row = classify_message(dict(self.messages[0], subject='Account message',
                                            body_excerpt=phrase.upper() + ' account'))
                self.assertEqual(row['classification'], 'registration_confirmation')


class GmailTableTests(unittest.TestCase):
    def test_fixture_table_contains_quotes_dates_and_only_extracted_evidence(self):
        result = import_mailbox(FIXTURE, ADDRESS)
        self.assertEqual(set(result), {'sites'})
        self.assertEqual(len(result['sites']), 4)
        github = next(row for row in result['sites'] if row['site'] == 'github.com')
        self.assertEqual(github['display_name'], 'GitHub')
        self.assertEqual(github['message_count'], 1)
        self.assertEqual(github['best_classification'], 'registration_confirmation')
        self.assertEqual(github['earliest_message_date'], '2026-01-01T09:00:00+00:00')
        self.assertEqual(github['latest_message_date'], github['earliest_message_date'])
        self.assertEqual(github['evidence_quote'], 'Welcome to GitHub')
        self.assertEqual(github['source_message_reference'], {
            'from_addr': 'accounts@github.com', 'date_iso': '2026-01-01T09:00:00+00:00',
            'subject': 'Welcome to GitHub',
        })
        unknown = next(row for row in result['sites'] if row['site'] == 'example.net')
        self.assertIsNone(unknown['platform'])
        self.assertEqual(unknown['display_name'], 'example.net')
        encoded = json.dumps(result)
        for forbidden in ('body_excerpt', 'Thanks for signing up', 'HTML-ONLY', 'Message-ID', 'to_addr'):
            self.assertNotIn(forbidden, encoded)

    def test_aggregation_selects_strongest_message_and_spans_dates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'same-site.mbox'
            samples = [
                ('Weekly newsletter', 'Mon, 05 Jan 2026 10:00:00 +0000'),
                ('Welcome to Example', 'Thu, 01 Jan 2026 10:00:00 +0000'),
                ('Reset your password', 'Sat, 03 Jan 2026 10:00:00 +0000'),
                ('New follower', 'invalid date'),
            ]
            with closing(mailbox.mbox(str(path))) as box:
                for subject, date in samples:
                    message = EmailMessage()
                    message['From'] = 'sender@notifications.example.com'
                    message['To'] = ADDRESS
                    message['Subject'] = subject
                    message['Date'] = date
                    message.set_content('local body that must never be exported')
                    box.add(message)
            rows = import_mailbox(path, ADDRESS)['sites']
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row['message_count'], 4)
            self.assertEqual(len(row['evidence']), 4)
            self.assertEqual(row['best_classification'], 'registration_confirmation')
            self.assertEqual(row['evidence_quote'], 'Welcome to Example')
            self.assertEqual(row['earliest_message_date'], '2026-01-01T10:00:00+00:00')
            self.assertEqual(row['latest_message_date'], '2026-01-05T10:00:00+00:00')

    def test_local_import_succeeds_with_network_connections_forbidden(self):
        with patch('socket.socket.connect', side_effect=AssertionError('Mailbox import attempted network access')):
            self.assertEqual(len(import_mailbox(FIXTURE, ADDRESS)['sites']), 4)

    def run_cli(self, directory, *arguments):
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        return subprocess.run([sys.executable, '-m', 'unincognito', '--data', 'must-not-create',
                               'gmail-import', *map(str, arguments)],
                              cwd=directory, env=env, capture_output=True, text=True, encoding='utf-8', timeout=30)

    def test_real_cli_writes_matching_json_without_creating_investigation_store(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'output/sites.json'
            completed = self.run_cli(directory, FIXTURE.resolve(), '--subject-email', ADDRESS, '--out', out)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(json.loads(completed.stdout), json.loads(out.read_text(encoding='utf-8')))
            self.assertEqual(len(json.loads(completed.stdout)['sites']), 4)
            self.assertFalse((Path(directory) / 'must-not-create').exists())

    def test_cli_missing_input_returns_error_without_writing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'sites.json'
            completed = self.run_cli(directory, Path(directory) / 'missing.mbox', '--out', out)
            self.assertEqual(completed.returncode, 2)
            self.assertIn('unincognito:', completed.stderr)
            self.assertEqual(completed.stdout, '')
            self.assertFalse(out.exists())

    def test_cli_refuses_to_overwrite_input_mailbox(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.mbox'
            path.write_bytes(FIXTURE.read_bytes())
            before = path.read_bytes()
            completed = self.run_cli(directory, path, '--out', path)
            self.assertEqual(completed.returncode, 2)
            self.assertIn('Output must not overwrite', completed.stderr)
            self.assertEqual(path.read_bytes(), before)

    def test_no_matching_recipient_returns_empty_sites(self):
        self.assertEqual(import_mailbox(FIXTURE, 'absent@example.org'), {'sites': []})


if __name__ == '__main__':unittest.main()
