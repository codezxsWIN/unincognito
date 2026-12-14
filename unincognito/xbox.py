"""Documented Xbox profile lookup; no username guessing or session-token scraping."""
import re
from .facts import public_facts

ENDPOINT = 'https://profile.xboxlive.com/users/batch/profile/settings'


def valid_xuid(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[1-9][0-9]{0,19}', value)) and int(value) <= 18446744073709551615


async def resolve_xbox(net, record):
    result = dict(record)
    result['lookup_facts'] = []
    account_id = record.get('account_id')
    if not valid_xuid(account_id):
        result.update(resolution_status='invalid_identifier', resolution='Connection ID is not a valid unsigned 64-bit Xbox ID; no lookup attempted')
        return result
    response = await net.async_post_json(ENDPOINT, {'userIds':[account_id], 'settings':['Gamertag']})
    if response.state == 'absent':
        response.state, response.note = 'unknown', 'Xbox batch endpoint unavailable; account absence is not established'
    result.update(lookup_source_url=response.url, lookup_source_hash=response.body_hash,
                  lookup_fetched_at=response.fetched_at, resolution_status=response.state,
                  resolution=response.note or 'Xbox lookup returned HTTP ' + str(response.status))
    if response.state != 'ok':
        return result
    data = response.json()
    profiles = data.get('profileUsers') if isinstance(data,dict) else None
    if not isinstance(profiles,list):
        response.state, response.note = 'malformed', 'Xbox profile response lacks profileUsers'
        result.update(resolution_status='malformed', resolution=response.note)
        return result
    matches = [p for p in profiles if isinstance(p,dict) and p.get('id') == account_id]
    if len(matches) != 1 or not isinstance(matches[0].get('settings'),list):
        response.state, response.note = 'unknown', 'Requested Xbox ID was not returned unambiguously; no account absence inferred'
        result.update(resolution_status='unknown', resolution=response.note)
        return result
    names = {s['value'] for s in matches[0]['settings'] if isinstance(s,dict) and s.get('id') == 'Gamertag'
             and isinstance(s.get('value'),str) and 0 < len(s['value']) <= 64}
    if len(names) > 1:
        response.state, response.note = 'unknown', 'Xbox response contains conflicting gamertags for the requested ID'
        result.update(resolution_status='unknown', resolution=response.note)
        return result
    values = {'xuid':account_id}
    if names:
        values['Gamertag'] = next(iter(names))
    result['lookup_facts'] = public_facts(response, values)
    result.update(resolution_status='resolved' if names else 'partial',
                  resolution='Xbox ID matched; current gamertag retrieved' if names else 'Xbox ID matched; gamertag was not available')
    return result
