"""Exact public email searches and fetched-page evidence using the existing provider."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape, unescape
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

from .email_public import mailbox_quote, public_url
from .model import now
from .platform_registry import identify_profile, platforms
from .search_relevance import context_anchors, context_matches, quoted


class _PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self.hidden, self.claimed_links = [], [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if (self.hidden or tag in ('script', 'style', 'noscript', 'nav', 'footer') or
                attrs.get('id') in ('wm-ipp-base', 'wm-ipp-print', 'donato') or
                attrs.get('role') in ('navigation', 'banner', 'contentinfo')):
            if tag not in ('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
                           'link', 'meta', 'param', 'source', 'track', 'wbr'):
                self.hidden.append(tag)
            return
        if tag == 'a':
            href = attrs.get('href')
            if isinstance(href, str) and href:self.links.append(href)
            if isinstance(href, str) and 'me' in attrs.get('rel','').split():
                self.claimed_links.append(href)
        if tag in ('p', 'div', 'br', 'li'):self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in self.hidden:
            position = len(self.hidden) - 1 - self.hidden[::-1].index(tag)
            del self.hidden[position:]

    def handle_data(self, data):
        if not self.hidden:self.parts.append(data)


def extract_page_evidence(body, page_url, address=''):
    parser = _PageText()
    parser.feed(body)
    text = unescape(' '.join(parser.parts))
    def destination(value):
        # Wayback rewrites outbound hrefs. Resolve the published destination,
        # never join /web/<timestamp>/https://... onto the original site's host.
        path = urlsplit(value).path
        match = re.match(r'^/web/\d{14}(?:[a-z_]+)?/(https?://.+)', path)
        if match:
            return match[1] + ('?' + urlsplit(value).query if urlsplit(value).query else '')
        resolved = urljoin(page_url, value)
        if urlsplit(resolved).hostname == 'web.archive.org':
            return None
        return resolved

    urls = list(dict.fromkeys(target for value in parser.links if (target := destination(value))))
    urls.extend(re.findall(r'https?://[^\s<>"\']+', text))
    records, seen, links = [], set(), []
    for url in urls:
        url = public_url(url)
        if url:
            url = urlsplit(url)._replace(fragment='').geturl()
        matched = identify_profile(url) if url else None
        platform_host = url and any(p.accepts_host(urlsplit(url).hostname) for p in platforms())
        document = url and re.search(r'/(?:@[^/]+/[^/?]+|posts/[^/?]+|feed/update/[^/?]+|[^/]+/status/\d+)', urlsplit(url).path)
        if url and url not in links and platform_host and (matched or document):
            links.append(url)
        if matched:
            handle = matched[1]
            profile_key = (matched[0].id, handle if matched[0].case_sensitive else handle.casefold())
            if profile_key not in seen:
                records.append(dict(handle=handle, profile_url=url, extraction='profile_url',
                                    platform=matched[0].name))
                seen.add(profile_key)
    pattern = r'(?:(?<![\w.+%\-])@|\bu/|\buser=|/(?:user|profile|in)/|/~)([\w](?:[\w.\-]{0,98}[\w])?)'
    paths = [urlsplit(url).path + '?' + urlsplit(url).query for url in urls if public_url(url)
             and (identify_profile(url) or not any(p.accepts_host(urlsplit(url).hostname) for p in platforms()))]
    for match in re.finditer(pattern, '\n'.join([text,*paths])):
        handle = match[1]
        if not any(record['handle'] == handle for record in records):
            records.append(dict(handle=handle, profile_url=None, extraction='handle_mention'))
    line=next((line.strip() for line in text.splitlines()
               if address and mailbox_quote(line,'text/plain',address)),'')
    return records,links,line


def extract_email_handles(body, page_url):
    return extract_page_evidence(body,page_url)[0]


def email_queries(address, subject=None):
    exact = quoted(address)
    hosts = ('github.com','pastebin.com','keybase.io','trello.com','disqus.com','medium.com','gitlab.com')
    anchors = context_anchors(subject)
    if not anchors:
        return [exact, *[f'{exact} site:{host}' for host in hosts]]
    queries = [exact, *[f'{exact} {quoted(anchor)} site:{host}' for host in hosts for anchor in anchors]]
    queries.extend(f'{quoted(address.split("@", 1)[0])} {quoted(anchor)}' for anchor in anchors)
    name = (subject or {}).get('name', '')
    if name and name not in ('Email seed', 'Profile seed'):
        queries.extend(f'{quoted(name)} {quoted(anchor)}' for anchor in anchors)
    return list(dict.fromkeys(queries))


def _archive_date(response, original_url):
    resolved = response.resolved_url or response.url
    match = re.fullmatch(
        r'https://web\.archive\.org/web/(\d{14})(?:id_)?/(https?://.+)', resolved
    )
    if not match or match[2] != original_url:
        return None
    try:
        return datetime.strptime(match[1], "%Y%m%d%H%M%S").replace(
            tzinfo=timezone.utc
        ).isoformat()
    except ValueError:
        return None


async def fetch_page_evidence(url, providers, address="", *, subject=None, required_text="", intent="", known_links=()):
    """Fetch a published URL once, with one historical fallback on 403/429."""
    profile = identify_profile(url)
    structured_page = None
    if (intent in ('handle', 'name') and profile and profile[0].id == 'github'
            and callable(getattr(providers, 'async_profile', None))):
        structured_page = await providers.async_profile(url)
        response = structured_page.response
    else:
        response = await providers.net.async_get(url)
    original_status = response.status
    archived = False
    archive_date = None
    archive_attempt = None
    if original_status in (403, 429) and not providers.net.exhaustion_reason():
        archive_url = "https://web.archive.org/web/2024/" + url
        historical = await providers.net.async_get(archive_url)
        capture_date = _archive_date(historical, url)
        archive_attempt = {
            "url": archive_url,
            "http_status": historical.status,
            "state": historical.state,
            "fetched_at": historical.fetched_at,
        }
        if historical.state == "ok" and historical.status == 200 and capture_date:
            response = historical
            archived, archive_date = True, capture_date
            structured_page = None

    row = {
        "type": "public_page_fetch_result",
        "method": "public_web_search",
        "page_url": url,
        "source_url": response.resolved_url or response.url,
        "page_hash": response.body_hash,
        "quote": "",
        "extracted_handles": [],
        "extracted_profiles": [],
        "platform_links": [],
        "fetched_at": response.fetched_at,
        "http_status": response.status,
        "original_http_status": original_status,
        "state": response.state,
        "reason": response.note,
        "archived": archived,
        "archive_date": archive_date,
        "confidence": "unknown",
    }
    if archive_attempt:
        row["archive_attempt"] = archive_attempt
    if response.status == 200 and not response.body.strip():
        row["state"] = "empty_response"
        return row
    if response.state != "ok" or response.status != 200:
        return row

    body = response.body
    if structured_page:
        body = structured_page.text + '\n' + '\n'.join(
            '<a href="'+escape(item[0], quote=True)+'">'+escape(item[1])+'</a>'
            for item in structured_page.links)
    extracted, links, line = extract_page_evidence(body, url, address)
    parser = _PageText()
    parser.feed(body)
    visible = ''.join(parser.parts)
    if intent == 'name' and subject and not profile:
        from .search_admission import specific_context
        matches = specific_context({'page_text':visible}, subject)
        distinctive = {key for key in ('college','employer') if subject.get('context',{}).get(key)}
        anchored = any(item['field'] in (distinctive or {'city'}) for item in matches)
        if not anchored:
            row.update(type='public_page_unattributed', state='needs_context',
                quote=next((line.strip() for line in visible.splitlines() if required_text.casefold() in line.casefold()), ''),
                reason='Name appears on this page without a supplied distinctive context anchor; no account attribution or expansion',
                admission=dict(status='needs_context', basis='name_only_public_mention', ownership='unverified',
                               reason='Public name mention lacks matching college/employer context',
                               specific_context_matches=matches),
                observed_handles=[item['handle'] for item in extracted], observed_platform_links=links)
            return row
    if profile and intent in ('handle', 'name'):
        from .namesake import check_namesake, html_profile_fields
        from .search_admission import profile_admission
        fields = ({key:structured_page.raw.get(key) for key in ('name','bio','company','location','blog')}
                  if structured_page else html_profile_fields(response.body, url))
        check = check_namesake(fields, subject or {}, source_url=row['source_url'],
                               source_hash=response.body_hash, fetched_at=response.fetched_at)
        row['declared_links'] = [dict(url=item[0], self_claim=True, quote=item[1],
            source_url=row['source_url'], source_hash=response.body_hash, fetched_at=response.fetched_at)
            for item in (structured_page.links if structured_page else []) if len(item)>2 and item[2]]
        admission = profile_admission(url, fields, check, subject, required_text if intent=='handle' else '', known_links, row['declared_links'])
        # GitHub publishes connected services in a separate endpoint from blog.
        # Read the existing social/README adapter before concluding that a
        # contextual alias has no shared public-account declaration.
        if (structured_page
                and check['decision'] != 'excluded' and
                callable(getattr(providers, 'async_profile_content', None))):
            content = await providers.async_profile_content(profile[1])
            row['additional_profile_sources'] = [dict(source_url=page.response.url,
                source_hash=page.response.body_hash, fetched_at=page.response.fetched_at,
                http_status=page.response.status, state=page.response.state) for page in content]
            for page in content:
                if page.response.state != 'ok' or page.response.status != 200:
                    continue
                row['declared_links'].extend(dict(url=item[0], self_claim=True, quote=item[1],
                    source_url=page.response.url, source_hash=page.response.body_hash, fetched_at=page.response.fetched_at)
                    for item in page.links if len(item)>2 and item[2])
            admission = profile_admission(url, fields, check, subject,
                required_text if intent=='handle' else '', known_links, row['declared_links'])
        row.update(namesake_check=check, namesake_status=check['decision'], admission=admission)
        if admission['status'] in ('rejected', 'needs_context'):
            row.update(type='public_page_rejected_profile' if admission['status']=='rejected' else 'public_profile_possible_namesake',
                       state='no_match' if admission['status']=='rejected' else 'needs_context',
                       reason=admission['reason'], quote=check['quote'])
            if admission['status']=='needs_context':
                row['namesake_status']='possible_namesake'
            return row
        if admission['basis']=='shared_published_profile_link':
            row['namesake_status']='published_link_candidate'
        if not any(item.get('profile_url')==url for item in extracted):
            extracted.append(dict(handle=profile[1], profile_url=url, platform=profile[0].name,
                                  extraction='fetched_profile_identity'))
    if address:
        quotation = line or mailbox_quote(
            response.body, response.headers.get("content-type", ""), address
        )
        if not quotation:
            row.update(type="email_public_page_no_match", state="no_literal_email")
            if subject is not None:
                row.update(namesake_status='possible_namesake',
                           reason='Fetched page does not contain the literal subject email; no identity or expansion admitted')
            return row
    else:
        if required_text:
            normalize = lambda text: ' '.join(text.casefold().split())
            term = normalize(required_text)
            profile = identify_profile(url)
            bound_profile = profile and normalize(profile[1]) == term
            qualified_profile = row.get('admission',{}).get('status')=='admitted'
            if not bound_profile and not qualified_profile and term not in normalize(visible):
                row.update(type="public_page_no_handle_match", state="no_match",
                           reason="Fetched page does not contain the searched handle; no handles enqueued")
                return row
        quotation = next(
            (line.strip() for line in visible.splitlines()
             if line.strip() and (not required_text or normalize(required_text) in normalize(line))),
            "",
        )
        if not quotation:
            quotation = next((line.strip() for line in visible.splitlines() if line.strip()), "")
        if not quotation and row.get('namesake_check'):
            quotation = row['namesake_check']['quote']
            row['quote_basis'] = 'parsed_profile_fields'
    row.update(
        type="email_in_public_page" if address else "public_page",
        quote=quotation,
        extracted_handles=list(dict.fromkeys(item["handle"] for item in extracted)),
        extracted_profiles=extracted,
        platform_links=links,
        confidence="medium",
    )
    if subject is not None and not address:
        # A post's author URL is reusable; a commenter or recommended author's
        # link is an observation, not authority to expand that person's accounts.
        owner = profile
        if not owner:
            parts = urlsplit(url)
            segments = parts.path.strip('/').split('/')
            for length in range(len(segments)-1, 0, -1):
                owner = identify_profile(parts._replace(path='/'+'/'.join(segments[:length]), query='', fragment='').geturl())
                if owner:
                    break
        if owner:
            if intent == 'handle' and not profile and required_text and (
                    owner[1] != required_text if owner[0].case_sensitive else owner[1].casefold() != required_text.casefold()):
                row.update(type='public_page_unattributed', state='needs_context', extracted_profiles=[],
                    extracted_handles=[], platform_links=[], observed_handles=row['extracted_handles'],
                    reason='The searched handle is only mentioned on another account owner\'s page; no expansion authority',
                    admission=dict(status='unverified', basis='content_owner_mismatch', ownership='unverified',
                                   reason='Published document belongs to a different platform account'))
                return row
            claimed = {urljoin(url,value) for value in parser.claimed_links}
            if structured_page:
                claimed.update(item[0] for item in structured_page.links if len(item)>2 and item[2])
            selected = [item for item in extracted if item.get('profile_url') in claimed or (
                (match := identify_profile(item.get('profile_url') or '')) and match[0].id == owner[0].id
                and (match[1] == owner[1] if match[0].case_sensitive else match[1].casefold() == owner[1].casefold()))]
            row.update(observed_handles=row['extracted_handles'], observed_platform_links=links,
                       extracted_profiles=selected, extracted_handles=list(dict.fromkeys(item['handle'] for item in selected)),
                       platform_links=[item['profile_url'] for item in selected if item.get('profile_url')])
    if subject is not None and identify_profile(url) and 'namesake_check' not in row:
        from .namesake import check_namesake, html_profile_fields
        check = check_namesake(
            html_profile_fields(response.body, url), subject,
            source_url=row["source_url"], source_hash=response.body_hash,
            fetched_at=response.fetched_at,
        )
        row["namesake_check"] = check
        row["namesake_status"] = check["decision"]
    if address and subject is not None:
        from .namesake import check_namesake
        parser = _PageText()
        parser.feed(response.body)
        fields = dict((row.get('namesake_check') or {}).get('fields_values') or {})
        matches = context_matches(' '.join(parser.parts) + ' ' + ' '.join(
            value for value in fields.values() if isinstance(value, str)), subject)
        fields['page_context_tokens'] = ' '.join(matches) or None
        check = check_namesake(fields, subject, source_url=row['source_url'],
                               source_hash=response.body_hash, fetched_at=response.fetched_at)
        if not matches and check['decision'] != 'excluded':
            check['decision'] = 'possible_namesake'
        check['context_fields_checked'] = ['city', 'college', 'employer']
        check['page_context_tokens_found'] = matches
        row.update(namesake_check=check, namesake_status=check['decision'], context_tokens_found=matches)
        if not matches or check['decision'] == 'excluded':
            row.update(type='email_public_page_possible_namesake', state=check['decision'],
                       confidence='unknown', reason='Literal email observed without matching subject context' if not matches
                       else 'Published profile contains conflicting subject context')
    return row


def search_profile_lead(hit, url, search, destination, subject, intent):
    """Retain a name-bound index observation when the destination is unreadable."""
    profile=identify_profile(url)
    if intent!='name' or not subject or not profile or destination.get('http_status') in (404,410):
        return None
    if destination.get('type')!='public_page_fetch_result' or destination.get('state') not in ('blocked','auth_required','rate_limited','unavailable','unknown'):
        return None
    normalize=lambda value:' '.join(re.findall(r'[^\W_]+',str(value).casefold()))
    name=normalize(subject.get('name',''))
    title=normalize(hit.get('title',''))
    snippet=normalize(hit.get('description',''))
    compact_name=name.replace(' ','')
    compact_handle=normalize(profile[1]).replace(' ','')
    title_match=bool(name and ' '+name+' ' in ' '+title+' ')
    handle_match=bool(compact_name and re.fullmatch(re.escape(compact_name)+r'\d*',compact_handle)
                      and ' '+name+' ' in ' '+snippet+' ')
    if not (title_match or handle_match):
        return None
    quote='\n'.join(part for part in (hit.get('title',''),hit.get('description','')) if part)
    return dict(type='public_profile_search_lead',method='public_web_search',page_url=url,
        indexed_url=hit.get('published_url',url),source_url=search.resolved_url or search.url,
        source_hash=search.body_hash,page_hash=search.body_hash,hash_basis='search_provider_response',
        quote=quote,quote_basis='search_index_title_and_snippet',fetched_at=search.fetched_at,
        http_status=search.status,state='unverified_search_lead',confidence='low',
        destination=dict(url=url,http_status=destination.get('http_status'),state=destination.get('state'),
                         reason=destination.get('reason'),fetched_at=destination.get('fetched_at')),
        reason='Search index names this profile; destination could not be read. Ownership is unverified; no automatic expansion.',
        admission=dict(status='search_lead',basis='exact_name_in_profile_index',ownership='unverified',
                       reason='Profile title or named handle matches the subject in the search index; destination unavailable'),
        extracted_profiles=[],extracted_handles=[],platform_links=[])


async def search_queries(queries, providers, address="", *, seen_urls=None, on_query=None,
                         subject=None, on_row=None, required_text="", intent="", known_links=()):
    """Keep one outcome per query and fetch each returned public URL once."""
    rows = []
    def record(row):
        rows.append(row)
        if on_row:
            on_row(row)
    seen = seen_urls if seen_urls is not None else set()
    intent = intent or ('email' if address else 'handle' if required_text else 'name' if subject else 'public_text')
    from .search_admission import within_query_site
    for query in queries:
        reason = providers.net.exhaustion_reason()
        if reason:
            record({
                "type": "email_search_budget_exhausted",
                "method": "public_web_search",
                "query": query,
                "state": "budget_exhausted",
                "reason": reason,
                "fetched_at": now(),
                "requested": False,
            })
            continue
        search, hits = await providers.async_search(query)
        if on_query:
            on_query(query)
        state = search.state
        kind = "email_search_results"
        if search.status == 429 or state == "rate_limited":
            kind, state = "email_search_rate_limited", "rate_limited"
        elif state != "ok":
            kind = "email_search_failed"
        elif not hits:
            kind, state = "email_search_no_results", "no_results"
        outcome = {
            "type": kind,
            "method": "public_web_search",
            "query": query,
            "state": state,
            "source_url": search.resolved_url or search.url,
            "fetched_at": search.fetched_at,
            "page_hash": search.body_hash,
            "http_status": search.status,
            "result_count": len(hits),
            "requested": bool(search.status),
            "returned_urls": [],
            "all_result_urls": [],
            "candidate_decisions": [],
            "search_hits": [{key:hit.get(key) for key in ('url','published_url','title','description','score','relevance_state')}
                            for hit in hits if isinstance(hit,dict)],
        }
        record(outcome)
        if state != "ok":
            continue
        for hit in hits:
            url = public_url(hit.get("url")) if isinstance(hit, dict) else None
            if not url:
                record({
                    "type": "public_page_fetch_result",
                    "method": "public_web_search",
                    "query": query,
                    "state": "skipped_with_reason",
                    "reason": "Search result has no usable public HTTP URL",
                    "fetched_at": search.fetched_at,
                })
                continue
            outcome["all_result_urls"].append(url)
            if not within_query_site(query, url):
                reason = 'Returned URL is outside the requested site; no destination fetch or account admission'
                outcome['candidate_decisions'].append(dict(url=url, status='rejected', reason=reason))
                record(dict(type='search_result_rejected', method='public_web_search', result_url=url,
                    query=query, source_url=search.resolved_url or search.url, page_hash=search.body_hash,
                    state='skipped_with_reason', classification='outside_query_site', reason=reason,
                    requested=False, fetched_at=search.fetched_at, confidence='unknown'))
                continue
            if hit.get('relevance_state') == 'low_relevance':
                record(dict(type='email_search_low_relevance', method='public_web_search',
                            query=query, source_url=url, state='low_relevance', classification='low_relevance',
                            score=hit.get('score'), relevance_floor=getattr(providers, 'min_relevance', 0.15),
                            reason='Provider relevance score missing or below the configured floor; page not fetched',
                            confidence='unknown', requested=False, fetched_at=search.fetched_at))
                continue
            if url in seen:
                continue
            seen.add(url)
            reason = providers.net.exhaustion_reason()
            if reason:
                record({
                    "type": "public_page_fetch_result",
                    "method": "public_web_search",
                    "page_url": url,
                    "query": query,
                    "state": "budget_exhausted",
                    "reason": reason,
                    "requested": False,
                    "fetched_at": now(),
                })
                continue
            row = await fetch_page_evidence(url, providers, address, subject=subject,
                                            required_text=required_text, intent=intent, known_links=known_links)
            record(dict(row, query=query))
            lead=search_profile_lead(hit,url,search,row,subject,intent)
            if lead:
                record(dict(lead,query=query))
            admitted = row.get('type') in ('public_page', 'email_in_public_page') and (
                row.get('admission',{}).get('status')=='admitted' or row.get('namesake_status') not in ('possible_namesake', 'excluded'))
            outcome['candidate_decisions'].append(dict(url=url,
                status='admitted' if admitted else row.get('admission',{}).get('status','withheld'),
                reason=row.get('reason') or row.get('admission',{}).get('reason') or row.get('state')))
            if admitted:
                outcome['returned_urls'].append(url)
            if row.get("namesake_check"):
                record(row["namesake_check"])
    return rows


async def search_email(email, providers, *, subject=None):
    return await search_queries(email_queries(email, subject), providers, address=email, subject=subject)


