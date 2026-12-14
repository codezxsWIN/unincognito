"""Bound a provider's executed page records to links actually published upstream."""
from __future__ import annotations

import ipaddress
import json
import re
from urllib.parse import urlsplit, urlunsplit

from .net import groq_search_payload


def medium_byline(text):
    """Read a rendered article byline, not names mentioned in article prose."""
    match=re.search(r'(?m)^# [^\n]+\n+([^\n]+)\n+((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b',text[:1200],re.I)
    if not match:
        return None
    return dict(name=match[1].strip(),quote=match[0])


def public_url(value):
    try:
        p = urlsplit(value)
        if p.scheme not in ('https', 'http') or not p.hostname or p.username or p.password:
            return None
        if p.port not in (None, 80, 443) or '.' not in p.hostname or p.hostname.endswith('.local'):
            return None
        try:
            if not ipaddress.ip_address(p.hostname).is_global:
                return None
        except ValueError:
            pass
        return urlunsplit((p.scheme, p.netloc, p.path, p.query, ''))
    except (ValueError, TypeError, AttributeError):
        return None


def reader_payload(url):
    if not public_url(url):
        raise ValueError('Expected a public source URL')
    payload = groq_search_payload(url)
    payload['messages'][0]['content'] = (
        'Open exactly the provided public URL with browser.open. Inspect only its published outbound links. '
        'You may open at most two linked pages, including a link-shortener destination. '
        'Do not search, infer URLs, sign in, or investigate commenters or other people. '
        'Do not follow links in comments, replies, recommendations, or navigation. Keep the final answer short.')
    return payload


def rendered_page_state(text, requested, returned):
    """Recognize the observed denial document, not prose discussing access errors."""
    lines=[]
    for line in text.splitlines():
        line=line.strip()
        if not line or line in ('URL:',requested,returned,'URL: '+requested,'URL: '+returned) or re.fullmatch(r'```\w*',line):
            continue
        lines.append(line)
    message=' '.join(lines).strip()
    return 'blocked' if message=='You do not have access to this site.' else 'ok'


def page_records(response, source_url):
    """Final model prose is never evidence; reject opens not linked by earlier records."""
    data = response.json()
    try:
        tools = data['choices'][0]['message']['executed_tools']
    except (KeyError, IndexError, TypeError):
        return []
    if not isinstance(tools, list):
        return []
    allowed = {public_url(source_url): None}
    records, seen = [], set()
    for tool in tools[:10]:
        if not isinstance(tool, dict) or tool.get('type') != 'browser.open' or tool.get('name') != 'browser.open':
            continue
        try:
            requested = public_url(json.loads(tool.get('arguments', '{}')).get('id'))
            items = tool['search_results']['results']
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
        if not requested or requested not in allowed or not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or requested in seen:
                continue
            returned = public_url(item.get('url'))
            if not returned:
                continue
            a,b=urlsplit(requested),urlsplit(returned)
            # Record returned aliases explicitly; do not rewrite paths or queries.
            alias=(a.hostname.removeprefix('www.')==b.hostname.removeprefix('www.') and
                   a.path==b.path and a.query==b.query and (a.scheme==b.scheme or (a.scheme=='http' and b.scheme=='https')))
            if returned!=requested and not alias:
                continue
            content = item.get('content')
            if not isinstance(content, str) or not content.strip():
                continue
            # Public rendering includes comments: they must not create subject links.
            text = re.sub(r'(?m)^L\d+:\s?', '', content)
            state=rendered_page_state(text,requested,returned)
            text = re.split(r'(?im)^\s*#{1,6}\s*(?:comments|replies|engagement|recommended|related|navigation|people also|you may also)\b', text)[0]
            links = []
            for match in re.finditer(r'https?://[^\s<>"\[\]`]+', text if state=='ok' else ''):
                target = public_url(match.group().rstrip(').,;'))
                if not target or target in (requested,returned):
                    continue
                start, end = text.rfind('\n', 0, match.start()) + 1, text.find('\n', match.end())
                quote = text[start:end if end >= 0 else len(text)].strip()
                links.append(dict(url=target, quote=quote))
                allowed.setdefault(target, returned)
            records.append(dict(url=returned, requested_url=requested, parent_url=allowed[requested], text=text[:10000], links=links[:20], state=state))
            seen.update((requested,returned))
            if len(records) >= 3:
                return records
    return records
