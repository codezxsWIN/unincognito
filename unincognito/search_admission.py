"""Search rank is not evidence that a returned account relates to the seed."""
import re
from urllib.parse import urlsplit

from .model import canonical
from .platform_registry import identify_profile


def url_key(url):
    try:
        return canonical(url)
    except (TypeError, ValueError, AttributeError):
        return url


def within_query_site(query, url):
    domains = re.findall(r'(?<!\w)site:([A-Za-z0-9.-]+)', query)
    host = (urlsplit(url).hostname or '').lower()
    return not domains or any(host == domain.lower() or host.endswith('.'+domain.lower()) for domain in domains)


def specific_context(values, subject):
    """Match a whole supplied city/college/employer, not generic 'student'/'AI'."""
    normalize = lambda value: ' '.join(re.findall(r'[^\W_]+', value.casefold()))
    observed = [normalize(value) for key, value in values.items()
                if key != 'name' and isinstance(value, str)]
    matched = []
    for key in ('city', 'college', 'employer'):
        value = (subject or {}).get('context', {}).get(key)
        if isinstance(value, str) and (anchor := normalize(value)):
            if any(' '+anchor+' ' in ' '+field+' ' for field in observed):
                matched.append(dict(field=key, value=value))
    return matched


def profile_admission(url, fields, check, subject, handle='', known_links=(), declared_links=()):
    profile = identify_profile(url)
    if not profile:
        return None
    platform, actual = profile
    same = bool(handle and (actual == handle if platform.case_sensitive else actual.casefold() == handle.casefold()))
    context = specific_context(fields, subject)
    declarations = [item for item in declared_links if isinstance(item, dict) and
                    item.get('self_claim') is True and item.get('source_hash') and item.get('quote')
                    and str(item.get('source_url','')).startswith(('http://','https://'))
                    and identify_profile(item.get('url'))]
    for key in ('blog',):
        value = fields.get(key)
        if isinstance(value, str) and identify_profile(value):
            declarations.append(dict(url=value, self_claim=True, source_url=check.get('source_url'),
                                     source_hash=check.get('source_hash'), quote=check.get('quote'), fetched_at=check.get('fetched_at')))
    published = {url_key(item['url']) for item in declarations}
    bridges = [item for item in known_links if item.get('self_claim') is True and
               item.get('source_hash') and item.get('quote') and
               str(item.get('source_url','')).startswith(('http://','https://')) and url_key(item.get('url')) in published]
    if check.get('decision') == 'excluded':
        status, basis, reason = 'rejected', 'context_mismatch', 'Fetched profile contains conflicting subject context'
    elif same:
        status, basis, reason = 'admitted', 'exact_profile_handle', 'Fetched profile URL identifies the exact searched handle; ownership remains unverified'
    elif bridges:
        status, basis, reason = 'admitted', 'shared_published_profile_link', 'Seed and fetched profile publish the same specific account URL; ownership remains unverified'
    elif check.get('name_match') and context:
        status, basis, reason = 'admitted', 'name_and_specific_context', 'Fetched profile name and a complete supplied context value match; ownership remains unverified'
    elif check.get('name_match'):
        status, basis, reason = 'needs_context', 'name_only', 'Name matches but contextual evidence is missing; no automatic expansion'
    else:
        status, basis, reason = 'rejected', 'unrelated_profile', 'Different profile handle with no matching subject name/context or published account bridge'
    return dict(status=status, basis=basis, reason=reason, searched_handle=handle,
                fetched_handle=actual, specific_context_matches=context, shared_links=bridges,
                matching_profile_declarations=[item for item in declarations
                    if any(url_key(item['url']) == url_key(bridge['url']) for bridge in bridges)],
                ownership='unverified')


def result_admissions(rows):
    """Reconcile individual fetches against aggregate results, including old runs.

    Aggregate returned_urls used to include pages later classified no_match.
    A provider record alone never overrides that failed fetch check.
    """
    rows = list(rows)
    outcomes, positives = {}, {}
    for row in rows:
        if row.get('type', '').endswith('_search_results'):
            for url in dict.fromkeys([*row.get('all_result_urls', []), *row.get('returned_urls', [])]):
                if not within_query_site(row.get('query', ''), url):
                    assessment = dict(status='rejected', basis='outside_query_site', reason='Returned URL is outside the requested site')
                else:
                    assessment = dict(status='unverified', basis='search_result_only', reason='Search result has no qualifying fetched-page evidence')
                outcomes.setdefault(url_key(url), dict(assessment, url=url, query=row.get('query', ''),
                    source_url=row.get('source_url', ''), fetched_at=row.get('fetched_at', '')))
    for row in rows:
        kind = row.get('type', '')
        url = row.get('page_url') or row.get('result_url')
        if not url and kind in ('email_search_low_relevance', 'search_result_rejected'):
            url = row.get('source_url')
        if not url:
            continue
        key = url_key(url)
        admission = row.get('admission')
        if row.get('query') and not within_query_site(row['query'], url):
            assessment = dict(status='rejected', basis='outside_query_site', reason='Returned URL is outside the requested site')
        elif admission:
            assessment = dict(admission)
        elif kind in ('public_page', 'email_in_public_page') and row.get('namesake_status') != 'excluded':
            assessment = dict(status='admitted', basis='fetched_page_observation', reason='A fetched page contains the required search evidence')
        elif kind == 'public_profile_possible_namesake':
            assessment = dict(status='needs_context', basis='name_only', reason='Fetched name matches; contextual evidence is missing')
        elif kind in ('public_page_no_handle_match', 'email_public_page_no_match',
                      'public_page_rejected_profile', 'search_result_rejected', 'email_search_low_relevance'):
            assessment = dict(status='rejected', basis=row.get('classification', kind),
                              reason=row.get('reason') or 'Fetched page did not match the required search evidence')
        else:
            continue
        record = dict(assessment, url=url, query=row.get('query', ''),
            source_url=row.get('source_url', url), source_hash=row.get('page_hash', row.get('source_hash', '')),
            fetched_at=row.get('fetched_at', ''), http_status=row.get('http_status'))
        if record['status'] in ('admitted', 'needs_context'):
            positives[key] = record
        else:
            outcomes[key] = record
    outcomes.update(positives)
    return outcomes
