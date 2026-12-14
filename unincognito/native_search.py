"""Bound public search results, separate from profile observations.

Search hits are leads only: a search result neither confirms that a profile is
currently reachable nor attributes the account to the subject.
"""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from .platform_registry import identify_profile


def scoped_profile_query(platform,subject):
    """Plan a registry-bound public search before spending a request."""
    host = urlsplit(platform.profile_url).hostname or ''
    if not host or '{' in host:
        raise ValueError('Platform has no fixed search host')
    values = [subject.get('name', '')]
    context = subject.get('context') or {}
    values.extend(context.get(key, '') for key in ('city', 'college', 'employer', 'occupation'))
    terms = ['"' + ' '.join(value.replace('"', ' ').split()) + '"'
             for value in values if isinstance(value, str) and value.strip()]
    return ' '.join(terms + ['site:' + host.removeprefix('www.')])


async def scoped_profile_search(providers, platform, subject):
    """Return actual site-scoped search hits, never account ownership claims."""
    query=scoped_profile_query(platform,subject)
    response, results = await providers.async_search(query)
    if response.state != 'ok':
        return query, response, []
    hits, seen = [], set()
    for result in results:
        if not isinstance(result, dict) or not isinstance(result.get('url'), str):
            continue
        url = result['url']
        try:
            parsed = urlsplit(url)
            valid = (parsed.scheme in ('http', 'https') and not parsed.username and not parsed.password
                     and parsed.port in (None, 80, 443) and platform.match(url) is not None)
        except (ValueError, TypeError):
            valid = False
        if valid and url not in seen:
            seen.add(url)
            hits.append(result)
    return query, response, hits


def soundcloud_people_url(query):
    if not isinstance(query, str) or not query.strip() or len(query) > 120:
        raise ValueError('SoundCloud people query must contain 1 to 120 characters')
    return 'https://soundcloud.com/search/people?' + urlencode({'q': query})


def _bound_search_url(url, query):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == 'https' and parsed.hostname in ('soundcloud.com', 'www.soundcloud.com')
                and not parsed.username and not parsed.password and parsed.port in (None, 443)
                and parsed.path.rstrip('/') == '/search/people' and not parsed.fragment
                and parse_qs(parsed.query, keep_blank_values=True) == {'q': [query]})
    except (ValueError, TypeError):
        return False


class _SoundCloudPeopleHTML(HTMLParser):
    """Read only heading links in SoundCloud's server-rendered no-script list."""
    def __init__(self, body):
        super().__init__(convert_charrefs=False)
        self.body = body
        self.offsets = [0]
        for line in body.splitlines(keepends=True):
            self.offsets.append(self.offsets[-1] + len(line))
        self.noscript = 0
        self.heading = 0
        self.current = None
        self.canonical = []
        self.results = []

    def _offset(self):
        line, column = self.getpos()
        return self.offsets[line - 1] + column

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == 'link' and 'canonical' in str(attr.get('rel', '')).lower().split():
            self.canonical.append(attr.get('href'))
        if tag == 'noscript':
            self.noscript += 1
        elif self.noscript and tag == 'h2':
            self.heading += 1
        elif self.noscript and self.heading and tag == 'a' and self.current is None:
            self.current = {'href': attr.get('href'), 'start': self._offset(), 'text': []}

    def handle_data(self, data):
        if self.current is not None:
            self.current['text'].append(data)

    def handle_entityref(self, name):
        if self.current is not None:
            self.current['text'].append('&' + name + ';')

    def handle_charref(self, name):
        if self.current is not None:
            self.current['text'].append('&#' + name + ';')

    def handle_endtag(self, tag):
        if tag == 'a' and self.current is not None:
            end = self._offset()
            match = re.match(r'</\s*a\s*>', self.body[end:], re.I)
            if match:
                self.current['quote'] = self.body[self.current['start']:end + match.end()]
                self.results.append(self.current)
            self.current = None
        elif tag == 'h2' and self.heading:
            self.heading -= 1
        elif tag == 'noscript' and self.noscript:
            self.noscript -= 1


async def soundcloud_people_search(providers, query):
    """Search SoundCloud's public people page, returning its exact result quotes.

    Return ``(Response, hits)``. Each hit contains a URL, display title and the
    exact HTML anchor from the response. Access errors and an empty result list
    do not establish profile absence or ownership.
    """
    endpoint = soundcloud_people_url(query)
    response = await providers.net.async_get(endpoint)
    if response.state != 'ok':
        return response, []
    if not response.headers.get('content-type', '').lower().startswith('text/html'):
        response.state, response.note = 'unknown', 'SoundCloud people search did not return HTML'
        return response, []
    if response.resolved_url and not _bound_search_url(response.resolved_url, query):
        response.state, response.note = 'unknown', 'SoundCloud people search resolved to a different URL or query'
        return response, []
    parser = _SoundCloudPeopleHTML(response.body)
    try:
        parser.feed(response.body)
        parser.close()
    except (ValueError, AssertionError):
        response.state, response.note = 'malformed', 'SoundCloud people search HTML could not be parsed'
        return response, []
    if len(parser.canonical) != 1 or not _bound_search_url(parser.canonical[0], query):
        response.state, response.note = 'unknown', 'SoundCloud people search canonical URL did not bind the requested query'
        return response, []
    hits, seen = [], set()
    for item in parser.results:
        href = item.get('href')
        if not isinstance(href, str):
            continue
        try:
            target = urljoin('https://soundcloud.com/', href)
            parsed = urlsplit(target)
            match = identify_profile(target)
            allowed = (parsed.scheme == 'https' and parsed.hostname in ('soundcloud.com', 'www.soundcloud.com')
                       and not parsed.username and not parsed.password and parsed.port in (None, 443)
                       and not parsed.query and not parsed.fragment and match and match[0].id == 'soundcloud')
        except ValueError:
            continue
        if not allowed:
            continue
        title = ' '.join(unescape(''.join(item['text'])).split())
        if not title or target in seen:
            continue
        seen.add(target)
        hits.append(dict(url=target, title=title[:500], quote=item['quote'][:2000]))
        if len(hits) == 10:
            break
    response.note = 'SoundCloud people search results are unverified leads, not profile or identity confirmation'
    return response, hits
