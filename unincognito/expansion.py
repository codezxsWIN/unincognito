"""Validate a saved account selection without issuing any network requests."""
from copy import deepcopy
from dataclasses import fields
from .model import Candidate,Evidence,canonical,digest,now
import json


def validate_expansion(previous,subject,mode,seed,confirmed):
    if confirmed is not True:
        raise PermissionError('Select this profile for the consenting subject before starting a deep dive')
    if not previous or previous.get('subject_id')!=subject['id'] or previous.get('mode')!=mode:
        raise ValueError('Choose a saved investigation for this identity and source mode')
    if previous.get('state')=='loading':
        raise ValueError('Wait for the source investigation to stop before starting a deep dive')
    if previous.get('consent_sha256')!=subject['consent_sha256']:
        raise PermissionError('Consent changed; start a new investigation before a deep dive')
    for key in ('occupation','city','college','employer'):
        current=subject.get('context',{}).get(key,'').casefold().strip()
        old=previous.get('subject_context',{}).get(key,'').casefold().strip()
        if current and current!=old:
            raise ValueError('Your identity brief changed; create a new investigation first')
    if not isinstance(seed,str):raise ValueError('Choose a discovered profile URL')
    selected=next((node for node in previous.get('graph',{}).get('nodes',[]) if node.get('url')==seed),None)
    if not selected or selected.get('kind') in ('linked_identifier','email_seed','discovered_handle','handle_lead','name_seed','breach_record'):
        raise ValueError('Deep dive must start from a discovered profile in this saved graph')
    from .account_review import disconnected_urls
    if seed in disconnected_urls(previous):
        raise ValueError('This connection was rejected; approve it before expanding')
    if previous.get('public_web_mode') and not selected.get('provided_seed'):
        from .account_review import decision_for
        if decision_for(previous,seed)!='confirmed':
            raise PermissionError('Approve this account with a tick before expanding its public content')
    from .account_review import decision_for
    if selected.get('operator_decision')=='excluded' and decision_for(previous,seed)!='confirmed':
        raise ValueError('This profile was excluded; correct the shortlist before investigating it')
    canonical(seed)
    return selected


def restore_nodes(graph):
    candidate_fields={field.name for field in fields(Candidate)}
    evidence_fields={field.name for field in fields(Evidence)}
    nodes={}
    for raw in graph.get('nodes',[]):
        if raw.get('kind') in ('linked_identifier','email_seed','discovered_handle'):continue
        values={key:deepcopy(value) for key,value in raw.items() if key in candidate_fields and key!='evidence'}
        values['evidence']=[Evidence(**{k:deepcopy(v) for k,v in item.items() if k in evidence_fields}) for item in raw.get('evidence',[])]
        node=Candidate(**values);nodes[node.url]=node
    return nodes


def snapshot_hash(previous):
    return digest(json.dumps(previous,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())


def set_outcome(result,state):
    if not result.get('expansion'):return
    expansion=dict(result['expansion'],state=state)
    if state!='loading':expansion.setdefault('completed_at',now())
    result['expansion']=expansion
    history=[dict(entry) for entry in result.get('expansion_history',[]) if entry.get('id')!=expansion['id']]
    result['expansion_history']=[*history,expansion]
    for node in result.get('graph',{}).get('nodes',[]):
        if node.get('url')==expansion.get('seed_url'):
            node['deep_dive_ids']=list(dict.fromkeys([*node.get('deep_dive_ids',[]),expansion['id']]))
            node['deep_dive_state']=state
