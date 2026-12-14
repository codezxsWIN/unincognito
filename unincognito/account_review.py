"""Operator decisions are separate from immutable public observations and scores."""
from collections import deque
from urllib.parse import urlsplit

from .platform_registry import identify_profile


def account_key(url):
    matched = identify_profile(url)
    if not matched:
        return url
    platform, handle = matched
    return (platform.id, urlsplit(url).hostname.lower().removeprefix('www.'),
            handle if platform.case_sensitive else handle.casefold())


def account_view(run):
    """Fold profile tab/case aliases for display, retaining all raw evidence."""
    groups, aliases, resources = {}, {}, []
    for node in run.get('graph', {}).get('nodes', []):
        url = node['url']
        key = account_key(url)
        old = groups.get(key)
        if old is None or node.get('provided_seed') or ('?' in old['url'] and '?' not in url):
            groups[key] = node
        if node.get('kind')=='repository_document' or ((urlsplit(url).hostname or '').lower().removeprefix('www.') == 'github.com' and not identify_profile(url)):
            resources.append(url)
    for node in run.get('graph', {}).get('nodes', []):
        aliases[node['url']] = groups[account_key(node['url'])]['url']
    for item in run.get('operator_confirmations', []):
        if item.get('account_url') and account_key(item['account_url']) in groups:
            aliases[item['account_url']] = groups[account_key(item['account_url'])]['url']
    from .search_admission import result_admissions, url_key
    rows = run.get('email_discovery_evidence') or run.get('graph', {}).get('evidence', [])
    admissions = result_admissions(rows)
    linked = {url_key(edge['target']) for edge in run.get('graph', {}).get('edges', [])
              if edge.get('type') in ('profile_publishes_url', 'profile_declares_account')
              and edge.get('source_hash')}
    supplied = {url_key(node['url']) for node in run.get('graph', {}).get('nodes', []) if node.get('provided_seed')}
    withheld = [item for key, item in admissions.items()
                if (item['status'] not in ('admitted', 'needs_context', 'search_lead') or item.get('basis') == 'name_only_public_mention')
                and key not in linked | supplied]
    unqualified = {url_key(item['url']) for item in withheld}
    not_admitted = [node['url'] for node in run.get('graph', {}).get('nodes', [])
                    if url_key(node['url']) in unqualified and decision_for(run, node['url']) != 'confirmed']
    return dict(aliases=aliases, resource_urls=resources, not_admitted_urls=not_admitted,
                withheld_search_results=withheld)


def latest_decisions(run):
    latest = {}
    for item in run.get('operator_confirmations', []):
        if (item.get('type') != 'operator_account_confirmation' or
                item.get('subject_id') != run.get('subject_id')):
            continue
        if item.get('consent_sha256'):
            if item['consent_sha256'] != run.get('consent_sha256'):
                continue
        elif not item.get('run_id') or item['run_id'] != run.get('run_id'):
            continue
        latest.pop(item['account_url'], None)
        latest[item['account_url']] = item
    return latest


def decision_for(run, url):
    item = next((item for target, item in reversed(list(latest_decisions(run).items()))
                 if account_key(target) == account_key(url)), {})
    return item.get('decision', 'confirmed' if item.get('confirmed') else 'withdrawn')


def reviewable(node):
    return (isinstance(node, dict) and not node.get('provided_seed') and
            node.get('kind') not in ('linked_identifier', 'email_seed', 'discovered_handle',
                                     'handle_lead', 'breach_record', 'name_seed') and
            urlsplit(node.get('url', '')).scheme in ('http', 'https'))


def disconnected_urls(run):
    """Prune a rejected account and descendants with no alternative active path.

    Source nodes/edges remain stored. Isolated pre-existing search leads are not
    mistaken for descendants; they remain reviewable in the lead directory.
    """
    graph = run.get('graph', {})
    rejected = {node['url'] for node in graph.get('nodes', [])
                if decision_for(run, node['url']) == 'rejected'}
    roots = {graph.get('seed_url'), 'subject:' + str(run.get('subject_id'))}
    roots.update(node['url'] for node in graph.get('nodes', []) if node.get('provided_seed'))
    roots.update(node['url'] for node in graph.get('nodes', [])
                 if decision_for(run, node['url']) == 'confirmed')
    adjacency = {}
    for edge in graph.get('edges', []):
        adjacency.setdefault(edge.get('parent', edge.get('source')), []).append(edge['target'])

    def reachable(blocked):
        found = roots - blocked
        queue = deque(found)
        while queue:
            for target in adjacency.get(queue.popleft(), []):
                if target not in blocked and target not in found:
                    found.add(target)
                    queue.append(target)
        return found

    return rejected | (reachable(set()) - reachable(rejected))
