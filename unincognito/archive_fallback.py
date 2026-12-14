"""Historical Wayback observations, separate from current platform responses.

Uses the Internet Archive CDX API: https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server
"""
from __future__ import annotations

import asyncio
from datetime import datetime
import re
from urllib.parse import urlencode, urlsplit

from .net import check_public
from .platform_registry import identify_profile
from .public_reader import public_url
from .providers import ProfileHTML
from .registry_adapters import BoundMetadata


def cdx_url(profile_url):
    """Request a bounded list of successful HTML captures for the exact URL."""
    return 'https://web.archive.org/cdx/search/cdx?' + urlencode({
        'url':profile_url, 'output':'json', 'fl':'timestamp,original,statuscode,mimetype',
        'filter':'statuscode:200', 'limit':'-5', 'matchType':'exact'})


def select_capture(payload, profile_url):
    """Bind the archived original, capture type and timestamp before fetching."""
    # CDX returns [] for a successful exact query with no captures, even when
    # output=json was requested. This is a bounded empty result, not malformed
    # JSON and not proof that no capture exists anywhere in the archive.
    if payload == []:
        return None
    if not isinstance(payload,list) or not payload or not isinstance(payload[0],list):
        raise ValueError('CDX response is not a JSON table')
    header=payload[0]
    required=('timestamp','original','statuscode','mimetype')
    if not all(isinstance(field,str) for field in header) or len(set(header))!=len(header) or any(field not in header for field in required):
        raise ValueError('CDX response lacks unique capture columns')
    columns={field:header.index(field) for field in required}
    captures=[]
    for row in payload[1:]:
        if not isinstance(row,list) or len(row)!=len(header):
            raise ValueError('Malformed CDX capture row')
        stamp,original,status,mime=(row[columns[k]] for k in required)
        if original!=profile_url or status!='200' or not isinstance(mime,str) or not mime.lower().startswith('text/html'):
            continue
        if not isinstance(stamp,str) or not re.fullmatch(r'\d{14}',stamp):continue
        try:datetime.strptime(stamp,'%Y%m%d%H%M%S')
        except ValueError:continue
        captures.append(stamp)
    return max(captures,default=None)


async def archive_fallback(providers, profile_url, original_response):
    """Return a separately labelled historic observation; never replace the live response.

    Caller should retain original_response unchanged and treat returned links as
    historical, unverified discovery leads, not current account existence or ownership.
    """
    result=dict(state='not_requested',original_url=profile_url,original_status=original_response.status,
                original_state=original_response.state,original_source_hash=original_response.body_hash,
                historical=True,identity_claim=False,links=[],facts=[],capture_timestamp=None)
    if original_response.status not in (403,429):
        result['note']='Archive fallback applies only to an actual 403 or 429 response';return result
    normalized=public_url(profile_url)
    if not normalized or normalized!=profile_url or urlsplit(profile_url).hostname=='web.archive.org':
        result.update(state='invalid_url',note='Expected a public, fragment-free profile URL');return result
    match=identify_profile(profile_url)
    if not match:
        result.update(state='unsupported',note='URL is not a registered profile route');return result
    platform,handle=match
    if providers.net.mode=='live':
        try:await asyncio.to_thread(check_public,profile_url)
        except (ValueError,OSError):
            result.update(state='blocked',note='Original profile host did not resolve to a public address');return result
    index_url=cdx_url(profile_url)
    index=await providers.net.async_get(index_url,api=True,_no_redirects=True)
    result.update(index_source_url=index.url,index_state=index.state,index_status=index.status,
                  index_hash=index.body_hash,index_fetched_at=index.fetched_at)
    if index.state!='ok':
        result.update(state='unavailable',note='CDX lookup failed; no archive absence conclusion');return result
    payload=index.json()
    try:stamp=select_capture(payload,profile_url)
    except ValueError as exc:
        result.update(state='malformed',note=str(exc));return result
    if stamp is None:
        result.update(state='no_capture',note='No exact-URL successful HTML capture returned in the bounded CDX window');return result
    archive_url='https://web.archive.org/web/'+stamp+'id_/'+profile_url
    captured=await providers.net.async_get(archive_url,_no_redirects=True)
    result.update(capture_timestamp=stamp,archive_url=archive_url,archive_status=captured.status,
                  archive_state=captured.state,archive_hash=captured.body_hash,archive_fetched_at=captured.fetched_at)
    if captured.state!='ok' or not captured.headers.get('content-type','').lower().startswith('text/html'):
        result.update(state='unavailable',note='Archive capture could not be read as HTML; live status is unchanged');return result
    if captured.resolved_url and captured.resolved_url!=archive_url:
        result.update(state='unbound',note='Archive response URL did not match the requested snapshot');return result
    meta=BoundMetadata();parser=ProfileHTML(profile_url)
    try:meta.feed(captured.body);parser.feed(captured.body)
    except (ValueError,AssertionError):
        result.update(state='malformed',note='Archived HTML could not be parsed');return result
    def bound(value):
        found=platform.match(value)
        return found is not None and (found==handle if platform.case_sensitive else found.casefold()==handle.casefold())
    if not meta.urls or not all(bound(url) for url in meta.urls):
        result.update(state='unbound',note='Archive page lacks canonical metadata bound to the exact profile');return result
    if meta.usernames and not all(name==handle if platform.case_sensitive else name.casefold()==handle.casefold() for name in meta.usernames):
        result.update(state='unbound',note='Archived username conflicts with the requested profile');return result
    fields={key:meta.fields[key] for key in ('og:title','og:description','description') if meta.fields.get(key)}
    result.update(state='historical',note='Archived page, not evidence of current account accessibility or ownership',
                  fields=fields,quote='\n'.join(meta.quotes)[:3000],
                  links=[dict(url=target,quote=quote,ownership_claim=False) for target,quote,claimed in parser.links
                         if claimed and public_url(target)][:100])
    return result
