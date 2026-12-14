"""Structured provider connection claims, separate from human identity scores."""
import json
import re
from urllib.parse import quote
from .model import canonical, digest


def add_identifier_nodes(graph, records, max_nodes, max_hops):
    """Project non-URL provider IDs for display; never enqueue them for HTTP."""
    index = {n['url']:n for n in graph['nodes']}
    omitted = set()
    for record in records:
        if record.get('target_url') or record.get('source_account') not in index:
            continue
        parent = index[record['source_account']]
        key = 'urn:unincognito:account:' + quote(record['service'],safe='') + ':' + quote(record['account_id'],safe='')
        hop = parent['hop'] + 1
        if hop > max_hops or (key not in index and len(index) >= max_nodes):
            omitted.add(key)
            continue
        if key not in index:
            node = dict(url=key,kind='linked_identifier',platform=record['service'],handle=record['display_name'],
                        account_id=record['account_id'],hop=hop,name=record['display_name'],text='',provided_seed=False,
                        state='ok' if record.get('resolution_status')=='resolved' else 'unknown',tier='linked',score=0.0,
                        explanation='Provider-published account identifier. No public profile URL or human-identity probability is inferred.',
                        calculation={'model':'linked-identifier-not-scored','identity_probability':None},evidence=[],facts=record.get('lookup_facts',[]))
            index[key]=node;graph['nodes'].append(node)
        node=index[key]
        if record.get('resolution_status')=='resolved':
            node['state']='ok';node['facts']=record.get('lookup_facts',[])
        evidence=dict(parent=record['source_account'],target=key,mechanism='crosslink',source_url=record['source_url'],
                      quote=record['quote'],source_hash=record['source_hash'],fetched_at=record['fetched_at'],hop=hop,
                      hard=record.get('provider_verified') is True,group=record['source_account'],connection=record,
                      detail='Published provider ID; link verification and profile lookup are separate from human identity')
        edge_id=digest((key+record['source_account']+record['source_hash']).encode())[:20]
        if not any(e.get('id')==edge_id for e in node['evidence']):
            evidence['id']=edge_id;node['evidence'].append(evidence)
            graph['edges'].append(dict(evidence,confidence=None,explanation=node['explanation']))
    graph['identifier_nodes_omitted']=len(omitted)
    return graph


def audit_connections(records):
    """Describe observed linkage without feeding cycles into identity arithmetic."""
    output = [dict(record) for record in records]
    index = {(canonical(c['source_account']), canonical(c['target_url'])): c
             for c in output if c.get('target_url')}
    for c in output:
        reverse = index.get((canonical(c['target_url']), canonical(c['source_account']))) if c.get('target_url') else None
        if reverse and reverse['source_account'] != c['source_account']:
            c['connection_status'] = 'reciprocal_links_observed'
            c['reciprocal_evidence'] = {k: reverse[k] for k in ('source_account', 'source_url', 'source_hash', 'fetched_at', 'quote')}
        else:
            c['connection_status'] = ('provider_reports_verified' if c.get('provider_verified') is True else
                                      'published_ownership_claim' if c.get('relation') == 'published_ownership_claim' else
                                      'unverified_connection')
            c['reciprocal_evidence'] = None
        # Common published destinations are useful discovery clues, not proof
        # of a shared human owner. Do not feed them back into score arithmetic.
        peers = {}
        if c.get('target_url'):
            for other in output:
                if (other.get('target_url') and canonical(other['target_url']) == canonical(c['target_url'])
                    and canonical(other['source_account']) != canonical(c['source_account'])):
                    peers.setdefault(canonical(other['source_account']), {k:other[k] for k in
                        ('source_account','source_url','source_hash','fetched_at','quote')})
        c['shared_destination_references'] = list(peers.values())[:5]
        c['shared_destination_references_omitted'] = max(0,len(peers)-5)
    return output


def discord_connections(items, source_url, source_account, response):
    if not isinstance(items, list):
        raise ValueError("Discord connections response is not a list")
    records, seen = [], set()
    for item in items[:200]:
        if not isinstance(item, dict):
            continue
        service, account_id, name = (item.get(k) for k in ('type', 'id', 'name'))
        if not all(isinstance(v, str) and 0 < len(v) <= 200 for v in (service, account_id, name)):
            continue
        # This engine follows publicly displayed, active connections only.
        if item.get('visibility') != 1 or item.get('revoked') is True:
            continue
        key = (service, account_id)
        if key in seen:
            continue
        seen.add(key)
        url = ''
        if service == 'youtube' and re.fullmatch(r'UC[A-Za-z0-9_-]{22}', account_id):
            url = 'https://youtube.com/channel/' + account_id
        elif service == 'steam' and re.fullmatch(r'[0-9]{17}', account_id):
            url = 'https://steamcommunity.com/profiles/' + account_id
        elif service == 'spotify' and re.fullmatch(r'[A-Za-z0-9_-]{1,100}', account_id):
            url = 'https://open.spotify.com/user/' + account_id
        elif service in ('github', 'reddit', 'twitter', 'twitch') and re.fullmatch(r'[A-Za-z0-9_.-]{1,60}', name):
            base = {'github': 'https://github.com/', 'reddit': 'https://reddit.com/user/',
                    'twitter': 'https://x.com/', 'twitch': 'https://twitch.tv/'}[service]
            url = base + quote(name, safe='')
        claim = {k: item[k] for k in ('type', 'id', 'name', 'verified', 'visibility', 'two_way_link') if k in item}
        records.append(dict(provider='discord', source_account=source_account,
                            source_url=source_url, source_hash=response.body_hash,
                            fetched_at=response.fetched_at, service=service, account_id=account_id,
                            display_name=name, target_url=url,
                            provider_verified=item.get('verified') if type(item.get('verified')) is bool else None,
                            relation='provider_connection', quote=json.dumps(claim, ensure_ascii=False),
                            resolution='profile_url' if url else 'No reliable public profile URL mapped; identifier retained',
                            identity_probability=None))
    return records
