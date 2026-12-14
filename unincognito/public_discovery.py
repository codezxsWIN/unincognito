"""Retrieve published links and name-derived leads before handle fan-out."""
from collections import deque
from urllib.parse import urlsplit

from .email_public import public_url
from .email_search import fetch_page_evidence, search_queries
from .model import canonical
from .platform_registry import identify_profile, platforms
from .public_expansion import _page_rows
from .search_relevance import context_anchors, quoted
from .search_admission import specific_context


def identity_queries(subject, observed_names=(), handles=()):
    """Independent context anchors find aliases that do not contain the seed."""
    supplied = subject.get('name', '').strip()
    names = [supplied] if supplied and '://' not in supplied else list(observed_names)
    queries = []
    for name in dict.fromkeys(names):
        if not name.strip() or len(name)>200 or '://' in name:
            continue
        queries.extend(f'{quoted(name)} {quoted(anchor)}' for anchor in context_anchors(subject))
        queries.extend(f'{quoted(name)} {quoted(handle)}' for handle in handles)
        queries.append(quoted(name))
    return list(dict.fromkeys(queries))[:6]


def published_declarations(rows):
    return [dict(url=row['target_url'], self_claim=True, source_url=row['source_url'],
                 source_hash=row['source_hash'], quote=row['quote'], fetched_at=row['fetched_at'])
            for row in rows if row.get('type') == 'profile_published_link' and row.get('self_claim')]


async def follow_seed_links(engine, state, *, page_limit=10):
    """Read actual linked URLs first; personal hubs precede platform destinations.

    A linked platform is read once. Further links on a personal hub are read at
    most two levels deep; arbitrary accounts never become crawling authorities.
    """
    rows = state['evidence']
    ledger = state['seed_link_queue'] = []
    seeds = engine.subject.get('seed_profiles', [])
    deep = getattr(engine, 'scan_profile', 'quick') == 'deep'
    seen = {canonical(url) for url in seeds}
    queue = deque()

    def enqueue(url, parent, depth, *, self_claim=False, follow=True):
        url = public_url(url)
        if not url:
            return
        key = canonical(url)
        if key in seen:
            return
        seen.add(key)
        entry = dict(url=url, parent_url=parent, depth=depth, state='queued',self_claim=self_claim,follow=follow)
        ledger.append(entry)
        parsed=urlsplit(url)
        parts=parsed.path.strip('/').split('/')
        if deep and (parsed.hostname or '').removeprefix('www.')=='github.com' and not identify_profile(url):
            owned={item['repository'].casefold():item for item in state.get('repository_queue',[])}
            repository='/'.join(parts[:2]).removesuffix('.git').casefold()
            if repository in owned:
                entry.update(state='covered_by_repository_api',reason='Owned repository metadata and README already read through bound API endpoints',
                             repository=owned[repository]['repository'],source_url=owned[repository].get('source_url'))
                return
            entry['follow']=False
            if not parts[0] or parts[0] in ('login','signup','contact','password_reset','features','pricing','marketplace','explore','topics','settings','search'):
                entry.update(state='skipped_with_reason',reason='Platform navigation is not a published identity destination')
                return
        if len(ledger) <= page_limit:
            queue.append(entry)
        else:
            entry.update(state='skipped_with_reason', reason='Published-link page limit reached')

    links = [row for row in rows if row.get('type') == 'profile_published_link' or
             (deep and row.get('type') == 'public_document_link')]
    is_platform = lambda url: any(p.accepts_host(urlsplit(url).hostname) for p in platforms())
    for row in sorted(links, key=lambda row: is_platform(row['target_url'])):
        enqueue(row['target_url'], row['parent_url'], 1, self_claim=row.get('self_claim',False),
                follow=(not deep and row.get('type')=='profile_published_link') or bool(row.get('self_claim')) or bool(identify_profile(row['target_url'])))
    while queue:
        entry = queue.popleft()
        reason = engine.net.exhaustion_reason()
        if reason:
            for pending in (entry, *queue):
                pending.update(state='budget_exhausted', reason=reason)
            break
        engine.stage = 'Reading published link: ' + entry['url']
        engine.emit_progress(force=True)
        matched=identify_profile(entry['url'])
        if deep and matched and not entry['self_claim']:
            row=await fetch_page_evidence(entry['url'],engine.providers,subject=engine.subject,
                required_text=engine.subject['name'],intent='name',known_links=published_declarations(rows))
            row.update(parent_url=entry['parent_url'],method='seed_published_link',discovery_path='direct_published_url')
            rows.append(row)
            entry.update(state=row['state'],http_status=row['http_status'],fetched_at=row['fetched_at'],admission=row.get('admission'))
            if row.get('admission',{}).get('status')=='admitted' and entry['depth']<3:
                for claim in row.get('declared_links',[]):
                    enqueue(claim['url'],entry['url'],entry['depth']+1,self_claim=True)
            engine.emit_progress(force=True)
            continue
        page = await engine.providers.async_profile(entry['url'])
        if deep and not entry['follow']:
            anchored=bool(engine.subject['name'].casefold() in page.text.casefold() and specific_context({'text':page.text},engine.subject))
            entry['follow']=anchored
            if not anchored:
                page.raw.update(context_is_biographical=False,content_kind='reference_document')
        pages=[page]
        if deep and matched and matched[0].id=='github' and page.response.state=='ok':
            pages.extend(await engine.providers.async_profile_content(matched[1]))
        entry.update(state=page.response.state, http_status=page.response.status,
                     fetched_at=page.response.fetched_at)
        for content in pages:
            observations, outbound = _page_rows(content, entry['url'])
            for row in observations:
                row.update(method='seed_published_link', discovery_path='direct_published_url')
            if observations:
                observations[0]['parent_url'] = entry['parent_url']
            rows.extend(observations)
            if entry['follow'] and entry['depth'] < (3 if deep else 2) and (deep or not is_platform(entry['url'])):
                for linked in observations:
                    if linked.get('type')=='profile_published_link':
                        enqueue(linked['target_url'],content.raw.get('document_url') or entry['url'],
                                entry['depth']+1,self_claim=linked.get('self_claim',False))
        engine.emit_progress(force=True)


async def discover_by_identity(engine, state, observed_names=()):
    """Use existing native user search and contextual web search, then verify pages."""
    rows = state['evidence']
    handles = [match[1] for url in engine.subject.get('seed_profiles', [])
               if (match := identify_profile(url))]
    plans = state['identity_search_queries'] = identity_queries(engine.subject, observed_names, handles)
    if getattr(engine, 'scan_profile', 'quick') == 'deep':
        domains = dict.fromkeys(platform.hosts[0].removeprefix('*.').removeprefix('www.')
                                for platform in platforms() if platform.hosts)
        supplied_name = engine.subject.get('name', '')
        if supplied_name and '://' not in supplied_name:
            plans.extend(f'{quoted(supplied_name)} site:{domain}' for domain in domains)
    if not plans:
        return
    name = engine.subject.get('name', '')
    if '://' in name:
        name = next(iter(observed_names), '')
    known = published_declarations(rows)
    seen = {canonical(url) for url in engine.subject.get('seed_profiles', [])}
    seen.update(canonical(row['page_url']) for row in rows if row.get('page_url'))

    def record_search(platform, response, hits):
        rows.append(dict(type='native_search_results', method='native_platform_search', platform=platform,
            query=name, source_url=response.url, page_hash=response.body_hash,
            fetched_at=response.fetched_at, http_status=response.status,
            state=response.state if response.state != 'ok' or hits else 'no_results',
            reason=response.note, result_count=len(hits), all_result_urls=[hit[0] for hit in hits],
            returned_urls=[], confidence='unknown'))

    engine.stage = 'Searching public profiles by name and context'
    engine.emit_progress(force=True)
    hits = await engine.providers.async_discover(name, on_result=record_search)
    queue = state['native_discovery_queue'] = [dict(url=url, state='queued') for url, _, _ in hits
                                             if canonical(url) not in seen]
    for entry in queue:
        url = entry['url']
        if canonical(url) in seen:
            entry.update(state='skipped_with_reason', reason='URL already read in this scan')
            continue
        reason = engine.net.exhaustion_reason()
        if reason:
            entry.update(state='budget_exhausted', reason=reason)
            continue
        seen.add(canonical(url))
        row = await fetch_page_evidence(url, engine.providers, subject=engine.subject,
                                       required_text=name, intent='name', known_links=known)
        row.update(method='native_platform_search', query=name, discovery_path='native_name_search')
        rows.append(row)
        entry.update(state=row['state'], admission=row.get('admission'), http_status=row['http_status'])
        if row.get('admission', {}).get('status') == 'admitted':
            for declaration in row.get('declared_links', []):
                rows.append(dict(type='profile_published_link', parent_url=url, target_url=declaration['url'],
                    method='native_platform_search', source_url=declaration['source_url'],
                    source_hash=declaration['source_hash'], fetched_at=declaration['fetched_at'],
                    quote=declaration['quote'], self_claim=True, ownership='unverified', confidence='medium'))
        engine.emit_progress(force=True)
    def record_web_row(row):
        rows.append(row)
        engine.emit_progress(force=True)

    # Retain each completed fetch immediately. A deadline halfway through a
    # later query must not discard all the earlier search/page observations.
    await search_queries(plans, engine.providers, seen_urls=seen, subject=engine.subject,
                         required_text=name, intent='name', known_links=known, on_row=record_web_row)
    # Reconcile against declarations learned later in this run. Native search
    # ordering must not decide whether a shared published account is noticed.
    from .search_admission import profile_admission
    known = published_declarations(rows)
    for row in rows:
        check = row.get('namesake_check')
        if not check or row.get('admission', {}).get('status') != 'needs_context':
            continue
        admission = profile_admission(row['page_url'], check['fields_values'], check,
                                      engine.subject, '', known, row.get('declared_links', []))
        if admission and admission['status'] == 'admitted':
            row.update(type='public_page', state='ok', admission=admission,
                       namesake_status='published_link_candidate')
            for declaration in row.get('declared_links', []):
                rows.append(dict(type='profile_published_link', parent_url=row['page_url'],
                    target_url=declaration['url'], method='native_platform_search', self_claim=True,
                    source_url=declaration['source_url'], source_hash=declaration['source_hash'],
                    fetched_at=declaration['fetched_at'], quote=declaration['quote'], confidence='medium'))
    if getattr(engine, 'scan_profile', 'quick') == 'deep':
        for row in list(rows):
            match = identify_profile(row.get('page_url', ''))
            if not match or match[0].id != 'github' or row.get('admission', {}).get('status') != 'admitted':
                continue
            def record_repository(content, url=row['page_url']):
                observations, _ = _page_rows(content, url)
                rows.extend(observations)
                engine.emit_progress(force=True)
            await engine.providers.async_repository_content(match[1], deep=True, on_page=record_repository)
        await follow_seed_links(engine, state, page_limit=engine.request_limit)
