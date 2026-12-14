"""Bounded reading of an operator-approved account and its published links."""
from collections import deque
import re
from urllib.parse import unquote, urljoin, urlsplit

from .account_review import decision_for, disconnected_urls
from .email_public import public_url
from .email_search import search_queries
from .model import canonical, digest
from .platform_registry import identify_profile, platforms


def public_contacts(text, links, *, source_url, source_hash, fetched_at, account_url):
    """Contact strings published in account content, never inferred ownership."""
    observations = []
    for line in text.splitlines():
        for value in re.findall(r'(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,63}\b', line):
            observations.append(('email', value.lower(), line.strip()))
        if re.search(r'\b(phone|tel|mobile|contact|call|whatsapp)\b', line, re.I):
            for value in re.findall(r'(?<!\w)\+?\d[\d ().-]{5,}\d(?!\w)', line):
                if 7 <= len(re.sub(r'\D', '', value)) <= 15:
                    observations.append(('phone', value.strip(), line.strip()))
    for href, quotation, *_ in links:
        scheme, _, value = href.partition(':')
        value = unquote(value.split('?', 1)[0]).strip()
        if scheme.lower() == 'mailto' and re.fullmatch(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,63}', value):
            observations.append(('email', value.lower(), quotation))
        elif scheme.lower() == 'tel' and re.fullmatch(r'\+?[\d ().-]+', value) and 7 <= len(re.sub(r'\D', '', value)) <= 15:
            observations.append(('phone', value, quotation))
    rows, seen = [], set()
    for kind, value, quotation in observations:
        key = (kind, value)
        if key in seen:
            continue
        seen.add(key)
        rows.append(dict(id=digest((source_url+'\n'+kind+'\n'+value).encode())[:20],
            type='public_contact', contact_type=kind, value=value,
            account_url=account_url, parent_url=account_url, source_url=source_url, source_hash=source_hash,
            quote=quotation, fetched_at=fetched_at, method='approved_account_content',
            confidence='medium', ownership='unverified',
            explanation='Published contact string; its owner has not been inferred.'))
    return rows


def contact_selection(previous, seed, contact_id):
    if not contact_id:
        return None
    node = next((node for node in previous.get('graph', {}).get('nodes', []) if node.get('url') == seed), {})
    if seed in disconnected_urls(previous) or not (node.get('provided_seed') or decision_for(previous, seed) == 'confirmed'):
        raise PermissionError('Approve the publishing account before searching a contact string')
    for row in previous.get('public_contacts', []):
        if (row.get('id') == contact_id and row.get('account_url') == seed and
                row.get('contact_type') in ('email', 'phone') and row.get('source_hash')):
            return row
    raise ValueError('Choose a contact actually published by this approved account')


def _page_rows(page, account_url):
    response = page.response
    source = page.raw.get('document_url') or response.resolved_url or response.url
    page_url = page.raw.get('document_url') or page.url
    common = dict(method='approved_account_content', page_url=page_url, source_url=source,
        source_hash=response.body_hash, page_hash=response.body_hash,
        fetched_at=response.fetched_at, http_status=response.status, state=response.state,
        reason=response.note, parent_url=account_url, confidence='medium')
    documentary = page.raw.get('context_is_biographical') is False
    if page.raw.get('content_kind'):
        common['content_kind'] = page.raw['content_kind']
    if response.state != 'ok' or response.status != 200 or not response.body.strip():
        return [dict(common, type='public_page_fetch_result', quote='',
                     state='empty_response' if response.status == 200 and not response.body.strip() else response.state)], []
    # Adapters bind these links to profile fields / owned documents. Do not
    # extract global platform navigation or reconstruct guessed account URLs.
    links = []
    for entry in page.links:
        url = public_url(urljoin(page_url, entry[0]))
        if url:
            url = urlsplit(url)._replace(fragment='').geturl()
        if url and url not in [link[0] for link in links]:
            links.append((url, entry[1] or url, bool(entry[2]) if len(entry)>2 else False))
    quote = next((line.strip() for line in page.text.splitlines() if line.strip()), '')
    rows = [dict(common, type='public_page', quote=quote, extracted_handles=[],
                 extracted_profiles=[], platform_links=[])]
    for url, quotation, self_claim in links:
        matched = identify_profile(url)
        profiles = [dict(handle=matched[1], platform=matched[0].name,
                         profile_url=url, extraction='published_link')] if matched else []
        rows.append(dict(common, type='public_document_link' if documentary and not self_claim else 'profile_published_link', target_url=url,
                         parent_url=page_url, quote=quotation, ownership='unverified',
                         extracted_profiles=profiles, self_claim=self_claim))
    contacts=public_contacts(page.text, page.links, source_url=source,
        source_hash=response.body_hash, fetched_at=response.fetched_at, account_url=account_url)
    if documentary:
        contacts=[dict(row,type='public_document_contact') for row in contacts]
    rows.extend(contacts)
    return rows, [url for url, *_ in links]


async def expand_approved_account(engine, state):
    previous = engine.public_expansion_from
    seed = engine.expansion['seed_url']
    blocked = disconnected_urls(previous)
    blocked_keys = {canonical(url) for url in blocked if url.startswith(('http://', 'https://'))}
    rows = state['evidence']
    ledger = state['account_expansion_queue'] = []
    page_limit = engine.expansion.get('new_node_budget', 45)
    seen = set()
    queue = deque()

    def enqueue(url, parent, depth, *, follow=False):
        url = public_url(url)
        if not url:
            return
        url = urlsplit(url)._replace(fragment='').geturl()
        key = canonical(url)
        if key in seen or key in blocked_keys:
            return
        seen.add(key)
        entry = dict(url=url, parent_url=parent, depth=depth, follow=follow, state='queued')
        ledger.append(entry)
        if len(ledger) <= page_limit:
            queue.append(entry)
        else:
            entry.update(state='node_limit', reason='New-page limit reached')

    selected_contact = contact_selection(previous, seed, getattr(engine, 'expansion_contact', None))
    if selected_contact:
        query = '"' + selected_contact['value'].replace('"', '') + '"'
        engine.stage = 'Searching public mentions of the selected published contact'
        rows.extend(await search_queries([query], engine.providers, subject=engine.subject,
                                         required_text=selected_contact['value'], intent='contact'))
        for row in rows:
            row['parent_url'] = seed
            row['contact_evidence_id'] = selected_contact['id']
        return

    enqueue(seed, seed, 0, follow=True)
    while queue:
        entry = queue.popleft()
        if engine.net.exhaustion_reason():
            entry.update(state='budget_exhausted', reason=engine.net.exhaustion_reason())
            for remaining in queue:
                remaining.update(state='budget_exhausted', reason=engine.net.exhaustion_reason())
            break
        url = entry['url']
        engine.stage = 'Reading approved-account content: ' + url
        engine.emit_progress(force=True)
        page = await engine.providers.async_profile(url)
        pages = [page]
        matched = identify_profile(url)
        # Only the selected account or another explicitly approved account gets
        # its owned repository content expanded. New leads await operator review.
        if entry['follow'] and page.response.state == 'ok' and matched and matched[0].id == 'github':
            pages.extend(await engine.providers.async_profile_content(matched[1]))
            pages.extend(await engine.providers.async_repository_content(matched[1]))
        entry.update(state=page.response.state, http_status=page.response.status,
                     fetched_at=page.response.fetched_at)
        for content in pages:
            observations, links = _page_rows(content, url)
            # The first fetch is linked from the actual publishing page, not root.
            if observations:
                observations[0]['parent_url'] = entry['parent_url']
            rows.extend(observations)
            if not entry['follow'] or entry['depth'] >= 2:
                continue
            for linked in links:
                same_site = urlsplit(linked).hostname == urlsplit(url).hostname
                # Personal sites can be read further; platform links are fetched
                # once, then await approval before additional account traversal.
                platform_host = any(p.accepts_host(urlsplit(linked).hostname) for p in platforms())
                follow = (not platform_host and (entry['depth'] == 0 or same_site)) or decision_for(previous, linked) == 'confirmed'
                enqueue(linked, content.raw.get('document_url') or url, entry['depth']+1, follow=follow)
        engine.emit_progress(force=True)
    engine.stage = 'Finished selected-account expansion'
