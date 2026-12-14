"""Public Gravatar profile metadata and URLs published in its JSON response."""
from __future__ import annotations

import hashlib
from html import unescape
import re

import httpx

from .email_public import public_url
from .model import now
from .platform_registry import identify_profile


def _profile_urls(value):
    """Walk public JSON fields, including URLs embedded in about text."""
    if isinstance(value, dict):
        for nested in value.values():
            yield from _profile_urls(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _profile_urls(nested)
    elif isinstance(value, str):
        for match in re.finditer(r'''https://[^\s<>"']+''', unescape(value)):
            candidate = match[0]
            if candidate != value:
                candidate = candidate.rstrip('.,;!?)')
            url = public_url(candidate)
            if url:
                yield url


def parse_gravatar_profile(data, expected_hash, fetched_at):
    """Return one profile evidence row, rejecting mismatched hash bindings."""
    if not isinstance(expected_hash, str) or not re.fullmatch(r'[a-f0-9]{64}', expected_hash):
        raise ValueError('Expected a normalized SHA-256 email identifier')
    entries = data.get('entry') if isinstance(data, dict) else None
    if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
        raise ValueError('Expected one public Gravatar profile')
    profile = entries[0]
    if profile.get('requestHash') not in (None, expected_hash):
        raise ValueError('Gravatar request hash mismatch')
    display_name = profile.get('displayName', '')
    about_me = profile.get('aboutMe', '')
    if not isinstance(display_name, str) or not isinstance(about_me, str):
        raise ValueError('Invalid Gravatar profile text fields')
    urls = list(dict.fromkeys(_profile_urls(profile)))
    source_url = 'https://en.gravatar.com/' + expected_hash
    candidates = []
    for url in urls:
        matched = identify_profile(url)
        candidates.append({
            'handle': matched[1] if matched else None,
            'platform': matched[0].name if matched else None,
            'profile_url': url,
            'source_url': source_url,
            'evidence_type': 'gravatar_published_link',
        })
    return {
        'type': 'gravatar_profile',
        'method': 'gravatar',
        'display_name': display_name,
        'about_me': about_me,
        'profile_urls': urls,
        'candidates': candidates,
        'source_url': source_url,
        'quote': (about_me or display_name)[:200],
        'fetched_at': fetched_at,
        'email_sha256': expected_hash,
        'confidence': 'medium',
    }


async def check_gravatar(email, session):
    """Read a public profile using the caller's async HTTP session."""
    digest = hashlib.sha256(email.strip().lower().encode('utf-8')).hexdigest()
    source_url = 'https://en.gravatar.com/' + digest

    def outcome(kind, evidence, status=None):
        return [{
            'type': kind,
            'method': 'gravatar',
            'source_url': source_url,
            'quote': evidence,
            'evidence': evidence,
            'fetched_at': now(),
            'email_sha256': digest,
            'http_status': status,
            'confidence': 'unknown',
        }]

    try:
        response = await session.get(source_url + '.json', follow_redirects=False)
    except httpx.RequestError:
        return outcome('gravatar_request_failed', 'Gravatar request failed')
    status = response.status_code
    if status == 404:
        return outcome('gravatar_not_found', 'Gravatar returned HTTP 404 for this profile hash', status)
    if status == 429:
        return outcome('gravatar_rate_limited', 'Gravatar returned HTTP 429', status)
    if status in (401, 403):
        return outcome('gravatar_blocked', f'Gravatar returned HTTP {status}', status)
    if status != 200:
        return outcome('gravatar_request_failed', f'Gravatar returned HTTP {status}', status)
    try:
        row = parse_gravatar_profile(response.json(), digest, response.extensions.get("observed_at") or now())
    except (TypeError, ValueError):
        return outcome('gravatar_parse_failure', 'Invalid Gravatar profile response', status)
    return [dict(row, http_status=status, source_hash=response.extensions.get("source_hash", ""))]
