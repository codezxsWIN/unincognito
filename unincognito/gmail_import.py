"""Local mailbox-export evidence; no network calls or raw-message persistence.

Message patterns describe historical mail content, not authenticated senders or
current site registration. Only extracted evidence enters the final site table.
"""
from __future__ import annotations

from contextlib import closing
from datetime import timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
import mailbox
from pathlib import Path
import re

from .platform_registry import platforms

BODY_LIMIT = 4096
TRANSACTIONAL_PREFIXES = {'mail', 'email', 'notifications', 'no-reply', 'accounts'}
# Deliberately local and limited; no suffix-list download during mailbox import.
COMMON_SECOND_LEVEL_SUFFIXES = {
    'co.uk', 'org.uk', 'ac.uk', 'com.au', 'net.au', 'org.au', 'co.nz',
    'co.in', 'firm.in', 'net.in', 'org.in', 'co.jp', 'com.br', 'com.cn',
    'com.sg', 'com.mx', 'co.za',
}
CONFIDENCE_TIERS = {
    'registration_confirmation': 'high', 'password_reset': 'high',
    'account_notification': 'medium', 'marketing': 'low', 'unknown': 'minimal',
}
CLASSIFICATION_RANK = {
    'registration_confirmation': 4, 'password_reset': 3,
    'account_notification': 2, 'marketing': 1, 'unknown': 0,
}
REGISTRATION_PATTERN = re.compile(
    r'\b(?:welcome to|confirm your|verify your|thanks for signing up|account created|'
    r'activate your|complete your registration)\b', re.IGNORECASE)
RESET_PATTERN = re.compile(r'\b(?:reset|password|recover)\b', re.IGNORECASE)
NOTIFICATION_PATTERN = re.compile(
    r'\b(?:comment reply|reply to your|replied to your|new (?:comment|reply|follower|mention)|'
    r'(?:mentioned|mentions|followed) you|started following you|commented on your)\b', re.IGNORECASE)
MARKETING_PATTERN = re.compile(r'\b(?:unsubscribe|newsletter|promotion|offers?)\b', re.IGNORECASE)


def _addresses(message, header):
    values = [str(value) for value in message.get_all(header, [])]
    result = []
    for _, address in getaddresses(values):
        if address.count('@') != 1 or any(char.isspace() for char in address):continue
        local, domain = address.rsplit('@', 1)
        if not local or not domain:continue
        try:domain = domain.rstrip('.').encode('idna').decode('ascii').lower()
        except UnicodeError:continue
        result.append(local + '@' + domain)
    return result


def _date_iso(value):
    try:
        stamp = parsedate_to_datetime(str(value))
        if stamp.utcoffset() is None:return None
        return stamp.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):return None


def _plain_excerpt(message):
    if (message.get_content_disposition() == 'attachment' or message.get_filename()
            or message.get_content_maintype() == 'message'):
        return ''
    if message.is_multipart():
        for part in message.iter_parts():
            text = _plain_excerpt(part)
            if text:return text
        return ''
    if message.get_content_type() != 'text/plain':return ''
    payload = message.get_payload(decode=True)
    if payload is None:payload = str(message.get_payload() or '').encode('utf-8', errors='replace')
    charset = message.get_content_charset() or 'utf-8'
    try:text = payload[:BODY_LIMIT].decode(charset, errors='replace')
    except LookupError:text = payload[:BODY_LIMIT].decode('utf-8', errors='replace')
    return text.encode('utf-8')[:BODY_LIMIT].decode('utf-8', errors='ignore')


def parse_mbox(path, subject_email=None):
    """Yield six normalized fields from one export or a directory of exports.

    To filtering is case-insensitive and does not rewrite Gmail dots or aliases.
    Dates without a valid timezone remain null instead of receiving invented dates.
    """
    source = Path(path)
    if not source.exists():raise FileNotFoundError(source)
    if source.is_dir():
        files = sorted((item for item in source.iterdir() if item.is_file() and item.suffix.lower() == '.mbox'),
                       key=lambda item: item.name.casefold())
        if not files:raise ValueError('Directory contains no .mbox files')
    elif source.is_file():files = [source]
    else:raise ValueError('Supply an mbox file or a directory containing .mbox files')
    target = subject_email.strip().casefold() if subject_email else None
    if target and (target.count('@') != 1 or any(char.isspace() for char in target)):
        raise ValueError('Supply a complete subject email address')
    factory = lambda stream: BytesParser(policy=policy.default).parse(stream)
    for filename in files:
        with closing(mailbox.mbox(str(filename), factory=factory, create=False)) as box:
            for message in box:
                recipients = _addresses(message, 'To')
                matching = next((address for address in recipients if address.casefold() == target), None)
                if target and matching is None:continue
                senders = _addresses(message, 'From')
                sender = senders[0] if senders else ''
                yield dict(from_addr=sender, from_domain=sender.rsplit('@', 1)[1] if sender else '',
                           to_addr=matching or (recipients[0] if recipients else ''),
                           subject=str(message.get('Subject', '')), date_iso=_date_iso(message.get('Date')),
                           body_excerpt=_plain_excerpt(message))


def identify_site(from_addr):
    """Map a claimed sender domain to a site, without authenticating that sender.

    Registered domains use a small suffix map. Unlisted multi-label suffixes are
    kept intact rather than guessing a registrable boundary for an unknown site.
    """
    domain = from_addr.rsplit('@', 1)[-1].rstrip('.').casefold() if '@' in from_addr else ''
    try:
        domain = domain.encode('idna').decode('ascii')
    except UnicodeError:
        domain = ''
    while domain.partition('.')[0] in TRANSACTIONAL_PREFIXES and '.' in domain:
        domain = domain.partition('.')[2]
    matches = []
    for platform in platforms():
        for host in platform.hosts:
            host = host.removeprefix('*.').removeprefix('www.').casefold()
            if domain == host or domain.endswith('.' + host):
                matches.append((len(host), platform))
    matched = max(matches, key=lambda item: item[0])[1] if matches else None
    labels = domain.split('.')
    suffix = '.'.join(labels[-2:])
    if suffix in COMMON_SECOND_LEVEL_SUFFIXES:
        site = '.'.join(labels[-3:])
    elif len(labels) > 2 and (len(labels[-1]) > 2 or len(labels[-2]) > 3):
        site = '.'.join(labels[-2:])
    else:
        site = domain
    return {'site': site, 'platform': matched.name if matched else None}


def extract_sites(messages):
    """Group extracted evidence by site, discarding body excerpts immediately."""
    sites = {}
    for message in messages:
        evidence = classify_message(message)
        identity = {key: evidence[key] for key in ('site', 'platform')}
        site = sites.setdefault(identity['site'], dict(**identity, messages=[]))
        site['messages'].append(evidence)
    return [sites[domain] for domain in sorted(sites)]


def classify_message(message):
    """Extract a historical mail-content claim; sender headers are not verified."""
    subject = message['subject']
    text = subject + '\n' + message['body_excerpt']
    # Activity mail commonly has an unsubscribe footer; activity takes priority.
    if REGISTRATION_PATTERN.search(text):
        classification = 'registration_confirmation'
    elif RESET_PATTERN.search(subject):
        classification = 'password_reset'
    elif message['from_addr'] and NOTIFICATION_PATTERN.search(subject):
        classification = 'account_notification'
    elif MARKETING_PATTERN.search(text):
        classification = 'marketing'
    else:
        classification = 'unknown'
    return dict(**identify_site(message['from_addr']), classification=classification,
                subject=subject, date_iso=message['date_iso'], from_addr=message['from_addr'],
                confidence_tier=CONFIDENCE_TIERS[classification])


def import_mailbox(path, subject_email=None):
    """Return only per-site evidence and header references, never raw mail/body."""
    result = []
    for group in extract_sites(parse_mbox(path, subject_email)):
        evidence = group['messages']
        best = max(evidence, key=lambda row: (
            CLASSIFICATION_RANK[row['classification']], row['date_iso'] or '',
            row['subject'], row['from_addr']))
        dates = [row['date_iso'] for row in evidence if row['date_iso'] is not None]
        result.append(dict(
            site=group['site'], platform=group['platform'],
            display_name=group['platform'] or group['site'] or 'Unknown sender',
            best_classification=best['classification'], confidence_tier=best['confidence_tier'],
            message_count=len(evidence), earliest_message_date=min(dates) if dates else None,
            latest_message_date=max(dates) if dates else None,
            evidence_quote=best['subject'],
            source_message_reference={key: best[key] for key in ('from_addr', 'date_iso', 'subject')},
            evidence=evidence,
        ))
    return {'sites': result}
