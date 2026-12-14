"""Declarative public-profile routes and adapters; no network activity on import."""
from __future__ import annotations
from dataclasses import dataclass,field
from functools import lru_cache
import inspect
from pathlib import Path
import re
from urllib.parse import parse_qs,quote,urlsplit,unquote
import yaml


@dataclass(frozen=True)
class Platform:
    id: str
    name: str
    hosts: tuple[str,...]
    profile_url: str
    profile_pattern: str
    probe_endpoint: str
    adapter: str
    positive_codes: tuple[int,...]
    negative_codes: tuple[int,...]
    ambiguous_codes: tuple[int,...]
    auth_requirement: str
    rate_limit_seconds: float
    legal_basis: str
    docs_url: str
    auth_required: str='none'
    handle_pattern: str=r'[A-Za-z0-9_.-]{1,100}'
    query_handle: str=''
    case_sensitive: bool=False
    options: dict=field(default_factory=dict)

    def accepts_host(self,host):
        host=(host or '').lower().removeprefix('www.')
        return any(host==item or (item.startswith('*.') and host.endswith(item[1:])) for item in self.hosts)

    def match(self,url):
        try:
            parsed=urlsplit(url)
            if parsed.scheme not in ('http','https') or parsed.username or parsed.password or not self.accepts_host(parsed.hostname):return None
            fan_route=self.id=='bandcamp' and (parsed.hostname or '').removeprefix('www.')=='bandcamp.com'
            pattern=self.options.get('fan_profile_pattern','(?!)') if fan_route else self.profile_pattern
            matched=re.fullmatch(pattern,parsed.path.rstrip('/') or '/')
            if not matched:return None
            handle=(parse_qs(parsed.query).get(self.query_handle,[''])[0] if self.query_handle else unquote(matched.groupdict().get('handle','')))
            if self.options.get('host_handle') and not fan_route:
                handle=parsed.hostname.split('.')[0]
                if self.id=='bandcamp' and (parsed.hostname!=handle+'.bandcamp.com' or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',handle)):
                    return None
            if fan_route and handle.casefold() in self.options.get('fan_reserved_handles',[]):return None
            if handle.casefold() in self.options.get('reserved_handles',[]):return None
            if handle.casefold() in self.options.get('additional_reserved_handles',[]):return None
            return handle if handle and re.fullmatch(self.handle_pattern,handle) else None
        except (ValueError,TypeError,re.error):return None

    def target(self,handle):
        if self.options.get('identifier_kind','handle')!='handle':return None
        if not isinstance(handle,str) or not re.fullmatch(self.handle_pattern,handle):return None
        actual=handle
        if self.options.get('handle_suffix') and '.' not in actual:
            actual+=self.options['handle_suffix']
        target=self.profile_url.format(handle=quote(actual,safe=''))
        if self.id=='bandcamp' and self.match(target) is None:return None
        return target

    def endpoint(self,handle):
        actual=handle
        if self.options.get('handle_suffix') and '.' not in actual:actual+=self.options['handle_suffix']
        return self.probe_endpoint.format(handle=quote(actual,safe=''))

    def targets(self,handle):
        target=self.target(handle)
        if self.id=='bandcamp':
            if self.options.get('identifier_kind','handle')!='handle' or not isinstance(handle,str) or not re.fullmatch(self.handle_pattern,handle):return ()
            fan=self.options['fan_profile_url'].format(handle=quote(handle,safe=''))
            return tuple(url for url in (fan,target) if url and self.match(url) is not None)
        if target is None:return ()
        if self.options.get('instances'):
            parsed=urlsplit(target)
            return tuple(parsed._replace(netloc=host).geturl() for host in self.options['instances'])
        return (target,)


def load_registry(path=None):
    source=Path(path) if path else Path(__file__).with_name('platforms.yaml')
    data=yaml.safe_load(source.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or data.get('version')!=1 or not isinstance(data.get('platforms'),list):
        raise ValueError('Platform registry must have version 1 and a platforms list')
    platforms=[];seen=set()
    required={key for key,descriptor in Platform.__dataclass_fields__.items() if key not in ('handle_pattern','query_handle','case_sensitive','options','auth_required')}
    for entry in data['platforms']:
        if not isinstance(entry,dict) or not required<=entry.keys():raise ValueError('Platform entry lacks required routing, access or adapter metadata')
        if entry['id'] in seen or not re.fullmatch(r'[a-z][a-z0-9_-]{0,40}',entry['id']):raise ValueError('Duplicate/invalid platform ID')
        if not re.fullmatch(r'[a-z][a-z0-9_]*',entry['adapter']):raise ValueError('Adapter must be a public function name')
        if entry.get('auth_required','none') not in ('none','bearer_token','oauth2_user_token','bot_token'):raise ValueError('Invalid authentication contract')
        if not .1<=float(entry['rate_limit_seconds'])<=3600:raise ValueError('Invalid platform rate limit')
        if set(entry['negative_codes'])&set(entry['ambiguous_codes']):raise ValueError('Ambiguous statuses cannot establish absence')
        if set(entry['negative_codes'])&{401,403,429}:raise ValueError('Authentication and rate limits cannot establish absence')
        for key in ('probe_endpoint','profile_url','docs_url'):
            if not entry[key].startswith('https://'):raise ValueError('Registry endpoints must use HTTPS')
        if not entry['legal_basis'] or not entry['auth_requirement']:raise ValueError('Access basis and auth requirements are required')
        re.compile(entry['profile_pattern']);re.compile(entry.get('handle_pattern',Platform.handle_pattern))
        values=dict(entry)
        for key in ('hosts','positive_codes','negative_codes','ambiguous_codes'):values[key]=tuple(values[key])
        platforms.append(Platform(**values));seen.add(entry['id'])
    return tuple(platforms)


@lru_cache(maxsize=1)
def platforms():return load_registry()


def identify_profile(url):
    for platform in platforms():
        handle=platform.match(url)
        if handle is not None:return platform,handle
    return None


async def fetch(providers,platform,url,handle):
    from . import registry_adapters
    adapter=getattr(registry_adapters,platform.adapter,None)
    if adapter is None or not inspect.iscoroutinefunction(adapter):raise ValueError('Missing async platform adapter: '+platform.adapter)
    for endpoint in (url,platform.endpoint(handle)):
        host=urlsplit(endpoint).hostname
        providers.net.minimum_intervals[host]=max(providers.net.minimum_intervals.get(host,0),platform.rate_limit_seconds)
    page=await adapter(providers,platform,url,handle)
    definitive=page.raw.get('definitive_absence') is True
    if page.response.status in platform.ambiguous_codes and page.response.state=='absent' and not definitive:
        page.response.state='unknown';page.response.note='Platform marks this response code as ambiguous'
    if page.response.state=='absent' and page.response.status not in platform.negative_codes and page.response.status!=200 and not definitive:
        page.response.state='unknown';page.response.note='No platform-specific absence contract for this status'
    if page.response.state=='ok' and page.response.status not in platform.positive_codes:
        page.response.state='unknown';page.response.note='Status is outside the documented positive response contract'
    # A parser can discover an error inside HTTP 200. Preserve that live
    # classification so a transient error cannot remain a cached success.
    # Offline receipts are inputs and must never be rewritten by replay.
    if providers.net.mode=='live' and page.response.status>0 and page.response.state!='ok':
        providers.net.authorize()
        providers.net.put(page.response)
    confirmed=(page.response.state=='ok' and bool(page.response.body.strip())
               and page.raw.get('profile_fetch_confirmed',True) is True)
    page.raw=dict(page.raw,registry_platform=platform.id,profile_fetch_confirmed=confirmed)
    page.raw['registry_observation']={
        'platform':platform.id,'handle':handle,'profile_url':url,
        'source_url':page.response.url,'state':page.response.state,'http_status':page.response.status,
        'quote':page.raw.get('account_quote',page.response.body[:1200]),
        'quote_format':page.raw.get('quote_format','source excerpt'),
        'profile_fetch_confirmed':confirmed,
        'fetched_at':page.response.fetched_at,'body_hash':page.response.body_hash,
        'note':page.response.note,'auth_requirement':platform.auth_requirement,
        'auth_required':platform.auth_required,
        'observation_type':'direct_public_response' if page.response.status else 'local_refusal_or_unavailable',
        'identity_claim':False,
        'profile_namespace':page.raw.get('profile_type',''),
    }
    event=getattr(page.response,'_event',None)
    if event is not None:event.update(state=page.response.state,note=page.response.note,platform=platform.id)
    return page
