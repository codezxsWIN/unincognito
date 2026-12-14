"""Public HTTP/API adapters. Account existence and human identity stay separate."""
from __future__ import annotations
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlsplit
from .facts import public_facts
import os
import uuid

HASHNODE_PROFILE_QUERY='query PublicProfile($username: String!) { user(username: $username) { id username name tagline location dateJoined deactivated socialMediaLinks { website github twitter linkedin instagram stackoverflow facebook youtube } } }'


def _public_url(value):
    try:
        parsed=urlsplit(value)
        return parsed.scheme in ('http','https') and bool(parsed.hostname) and not parsed.username and not parsed.password and parsed.port in (None,80,443)
    except (ValueError,TypeError):return False


def _stack_payload(providers,response):
    """Validate the shared API envelope and honor provider backoff before parsing users."""
    if response.state!='ok' and response.status!=400:
        if response.status in (404,410):
            response.state,response.note='unknown','Stack Exchange API route unavailable; no account-absence conclusion'
        return None
    try:payload=json.loads(response.body)
    except (ValueError,TypeError):
        response.state,response.note='malformed','Stack Exchange API response is not valid JSON';return None
    if not isinstance(payload,dict):
        response.state,response.note='malformed','Stack Exchange API response is not an object';return None
    if 'backoff' in payload:
        seconds=payload['backoff']
        if type(seconds) is not int or not 0<=seconds<=86400:
            response.state,response.note='malformed','Invalid Stack Exchange API backoff';return None
        if seconds and providers.net.mode=='live' and not getattr(response,'_event',{}).get('cached',False):
            providers.net.remember_cooldown('api.stackexchange.com',seconds)
    if 'error_id' in payload:
        error_id=payload['error_id'];error_name=payload.get('error_name')
        if type(error_id) is not int or not isinstance(error_name,str) or not re.fullmatch(r'[a-z_]+',error_name):
            response.state,response.note='malformed','Invalid Stack Exchange API error fields';return None
        throttled=error_name=='throttle_violation' or error_id==502
        unavailable=error_id in (500,503)
        response.state='rate_limited' if throttled else 'unavailable' if unavailable else 'blocked' if error_id in (401,402,403,405,406) else 'unknown'
        response.note='Stack Exchange API error: '+error_name
        if (throttled or unavailable) and not payload.get('backoff') and providers.net.mode=='live' and not getattr(response,'_event',{}).get('cached',False):
            providers.net.remember_cooldown('api.stackexchange.com',60)
        return None
    if response.status==400:
        response.state,response.note='unknown','Stack Exchange HTTP 400 response lacks a typed API error';return None
    if not isinstance(payload.get('items'),list) or type(payload.get('has_more')) is not bool:
        response.state,response.note='malformed','Stack Exchange API lacks an items list or coverage flag';return None
    return payload


async def stackoverflow_profile(providers,platform,url,handle):
    from .providers import Page,ProfileHTML
    from html import unescape
    response=await providers.net.async_get(platform.endpoint(handle),api=True)
    page=Page(url,response)
    payload=_stack_payload(providers,response)
    if payload is None:return page
    items=payload['items']
    if len(items)!=1:
        response.state,response.note='unknown','No unique accessible Stack Overflow user record returned; no account-absence conclusion';return page
    user=items[0]
    if not isinstance(user,dict) or type(user.get('user_id')) is not int or user['user_id']<=0 or (handle.isdigit() and user['user_id']!=int(handle)):
        response.state,response.note='unknown','Stack Overflow site user ID did not match the requested ID';return page
    if not isinstance(user.get('display_name'),str) or not user['display_name'].strip() or not _platform_url_bound(platform,user.get('link'),str(user['user_id'])):
        response.state,response.note='unknown','Stack Overflow response lacks a bound public profile link and display name';return page
    about=user.get('about_me','')
    if not isinstance(about,str):
        response.state,response.note='malformed','Stack Overflow about_me is not text';return page
    parser=ProfileHTML(user['link'])
    try:parser.feed(about)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Stack Overflow about_me markup is invalid';return page
    fields={key:user[key] for key in ('user_id','account_id','display_name','link','about_me','website_url','location','creation_date','user_type') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    links=[(target,quote_text,False) for target,quote_text,*_ in parser.links if target.startswith(('https://','http://'))]
    website=user.get('website_url')
    if isinstance(website,str) and _public_url(website):links.append((website,json.dumps({'website_url':website}),False))
    # The network account ID and site user ID are distinct namespaces. Only a
    # provider-supplied account_id may form this association.
    account_id=user.get('account_id')
    if type(account_id) is int and account_id>0:
        links.append(('https://stackexchange.com/users/'+str(account_id),json.dumps({'account_id':account_id,'user_id':user['user_id']}),True))
    return Page(user['link'],response,unescape(user['display_name']),' '.join(parser.words),links=links[:100],
        raw=dict(registry_platform=platform.id,account_quote=quotation,api_has_more=payload['has_more'],network_account_id=account_id),
        facts=public_facts(response,fields))


async def stackexchange_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(platform.endpoint(handle),api=True)
    page=Page(url,response)
    payload=_stack_payload(providers,response)
    if payload is None:return page
    if not payload['items']:
        response.state,response.note='unknown','No accessible associated accounts returned; no network-account-absence conclusion';return page
    if len(payload['items'])>100:
        response.state,response.note='malformed','Associated-account response exceeds requested page size';return page
    accounts=[];links=[];seen=set()
    known_sites={'stackoverflow.com','serverfault.com','superuser.com','askubuntu.com','mathoverflow.net','stackapps.com'}
    for account in payload['items'][:100]:
        if not isinstance(account,dict) or type(account.get('account_id')) is not int or account['account_id']!=int(handle):
            response.state,response.note='unknown','Associated account belongs to a different network account ID';return page
        user_id=account.get('user_id');site=account.get('site_url');name=account.get('site_name')
        if type(user_id) is not int or user_id<=0 or not isinstance(name,str) or not name.strip() or not isinstance(site,str) or not _public_url(site):
            response.state,response.note='malformed','Associated account has invalid site metadata or site user ID';return page
        parsed=urlsplit(site);host=parsed.hostname or ''
        allowed=host in known_sites or host.endswith(('.stackexchange.com','.stackoverflow.com')) or host in {'meta.'+value for value in known_sites}
        if not allowed or parsed.path not in ('','/') or parsed.query or parsed.fragment:
            response.state,response.note='unknown','Associated account site URL is outside the documented network';return page
        key=(site.rstrip('/'),user_id)
        if key in seen:continue
        seen.add(key)
        fields={key:account[key] for key in ('account_id','user_id','site_name','site_url','user_type') if key in account}
        accounts.append(fields)
        links.append((site.rstrip('/')+'/users/'+str(user_id),json.dumps(fields,ensure_ascii=False),True))
    quotation=json.dumps(dict(account_id=int(handle),associated_accounts=accounts,has_more=payload['has_more']),ensure_ascii=False)
    if payload['has_more']:response.note='Bounded associated-account page; additional accounts were not fetched'
    return Page(url,response,'Stack Exchange account '+handle,quotation,links=links,
        raw=dict(registry_platform=platform.id,account_quote=quotation,api_has_more=payload['has_more']),
        facts=public_facts(response,{'account_id':int(handle)}))


class PublicProfileMarkup(HTMLParser):
    """Collect bounded script text and Wattpad's focal profile panel only."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.scripts=[];self.current_script=[];self.names=[];self.about=[];self.profile_panels=0
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);classes=set(attrs.get('class','').split())
        if tag in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):return
        in_profile=any('profile-layout' in values for _,values in self.stack)
        if 'profile-layout' in classes:self.profile_panels+=1
        selected=classes & {'profile-layout'}
        if in_profile and 'profile-name' in classes:self.names.append('');selected.add('profile-name')
        if in_profile and 'about-info' in classes:self.about.append('');selected.add('about-info')
        self.stack.append((tag,selected))
        if tag=='script':self.current_script=[]
    def handle_data(self,data):
        if self.stack and self.stack[-1][0]=='script':self.current_script.append(data);return
        if any(tag in ('script','style','noscript') for tag,_ in self.stack):return
        if self.names and any('profile-name' in values for _,values in self.stack):self.names[-1]+=data
        if self.about and any('about-info' in values for _,values in self.stack):self.about[-1]+=data
    def handle_endtag(self,tag):
        if tag=='script' and self.stack and self.stack[-1][0]=='script':self.scripts.append(''.join(self.current_script));self.current_script=[]
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0]==tag:del self.stack[index:];break


async def soundcloud_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE
    from .model import canonical
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=PublicProfileMarkup()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','SoundCloud public profile markup could not be parsed';return page
    users=[]
    for script in parser.scripts:
        for match in re.finditer(r'(?:^|[;\n])\s*window\.__sc_hydration\s*=\s*',script):
            try:data,_=json.JSONDecoder().raw_decode(script[match.end():].lstrip())
            except ValueError:continue
            if not isinstance(data,list):continue
            for item in data[:300]:
                if not isinstance(item,dict) or item.get('hydratable')!='user' or not isinstance(item.get('data'),dict):continue
                user=item['data']
                if user.get('kind')=='user' and isinstance(user.get('permalink'),str) and user['permalink'].casefold()==handle.casefold() and _platform_url_bound(platform,user.get('permalink_url'),handle):users.append(user)
    if not _platform_url_bound(platform,response.resolved_url or url,handle) or len(users)!=1:
        response.state,response.note='unknown','SoundCloud requires one matching user hydration record; tracks, recommendations and generic pages are unresolved';return page
    user=users[0]
    if type(user.get('id')) is not int or user['id']<=0 or not isinstance(user.get('username'),str) or not user['username'].strip():
        response.state,response.note='malformed','SoundCloud user ID or display username is invalid';return page
    fields={key:user[key] for key in ('id','kind','permalink','permalink_url','username','full_name','description','created_at','url') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('full_name') if isinstance(user.get('full_name'),str) and user['full_name'].strip() else user['username']
    description=user.get('description') if isinstance(user.get('description'),str) else ''
    links=[];website=user.get('url')
    if isinstance(website,str) and website.startswith(('https://','http://')):
        try:
            target=canonical(website)
            if target!=canonical(url):links.append((target,json.dumps({'url':website},ensure_ascii=False),True))
        except ValueError:pass
    links.extend((target,target,False) for target in URL_RE.findall(description) if target not in {item[0] for item in links})
    return Page(url,response,name,description,links=links[:100],raw=dict(reusable_handle=user['permalink'],account_quote=quotation),facts=public_facts(response,fields))


async def wattpad_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=PublicProfileMarkup();metadata=BoundMetadata()
    try:parser.feed(response.body);metadata.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Wattpad public profile markup could not be parsed';return page
    names=[name.strip() for name in parser.names if name.strip()]
    bound=bool(metadata.urls) and all(_platform_url_bound(platform,value,handle) for value in metadata.urls)
    if parser.profile_panels!=1 or len(names)!=1 or not bound or not _platform_url_bound(platform,response.resolved_url or url,handle):
        response.state,response.note='unknown','Wattpad requires one rendered profile panel and name bound to the requested canonical account; titles alone are insufficient';return page
    description=' '.join(value.strip() for value in parser.about if value.strip())
    fields=dict(profile_name=names[0],profile_url=metadata.urls[0],about=description)
    quotation=json.dumps(fields,ensure_ascii=False)
    links=[(target,target,False) for target in URL_RE.findall(description)][:100]
    return Page(url,response,names[0],description,links=links,raw=dict(reusable_handle=handle,account_quote=quotation),facts=public_facts(response,fields))


async def hashnode_profile(providers,platform,url,handle):
    from .providers import Page
    from .model import canonical
    response=await providers.net.async_post_json(platform.probe_endpoint,dict(query=HASHNODE_PROFILE_QUERY,variables={'username':handle}))
    page=Page(url,response)
    if response.state!='ok':
        if response.state=='absent':response.state,response.note='unknown','Hashnode GraphQL route unavailable; no user-account absence conclusion'
        return page
    payload=response.json()
    if response.state!='ok':return page
    if not isinstance(payload,dict):
        response.state,response.note='malformed','Hashnode GraphQL response is not an object';return page
    errors=payload.get('errors',[])
    if not isinstance(errors,list):
        response.state,response.note='malformed','Hashnode GraphQL errors field is not an array';return page
    if errors:
        if (len(errors)==1 and isinstance(errors[0],dict) and
            errors[0].get('message')=='User not found' and errors[0].get('path')==['user'] and
            isinstance(errors[0].get('extensions'),dict) and errors[0]['extensions'].get('code')=='NOT_FOUND' and
            isinstance(payload.get('data'),dict) and 'user' in payload['data'] and payload['data']['user'] is None):
            response.state='absent';response.note='Hashnode returned User not found for the requested username'
            page.raw['definitive_absence']=True
            return page
        codes={e.get('extensions',{}).get('code') for e in errors if isinstance(e,dict) and isinstance(e.get('extensions',{}),dict) and isinstance(e.get('extensions',{}).get('code'),str)}
        response.state='blocked' if codes & {'UNAUTHENTICATED','FORBIDDEN'} else 'rate_limited' if codes & {'RATE_LIMITED','TOO_MANY_REQUESTS'} else 'unknown'
        response.note=('BLOCKED-AUTH: ' if 'UNAUTHENTICATED' in codes else '')+'Hashnode GraphQL errors: '+(', '.join(sorted(codes)) or 'unspecified; no partial profile accepted')
        if response.state=='rate_limited' and providers.net.mode=='live':
            providers.net.remember_cooldown(urlsplit(platform.probe_endpoint).hostname,30)
            response.note+='; 30-second fallback cooldown for GraphQL rate limits'
        return page
    data=payload.get('data');user=data.get('user') if isinstance(data,dict) else None
    if not isinstance(user,dict):
        response.state,response.note='unknown','Hashnode returned no public user object; no account-absence conclusion';return page
    if not isinstance(user.get('username'),str) or user['username'].casefold()!=handle.casefold() or not isinstance(user.get('id'),str) or not user['id'].strip() or len(user['id'])>200 or user.get('deactivated') is True:
        response.state,response.note='unknown','Hashnode user is unbound or deactivated';return page
    description=user.get('tagline')
    if description is None:description=''
    social=user.get('socialMediaLinks')
    if social is None:social={}
    if not isinstance(description,str) or not isinstance(social,dict) or (user.get('deactivated') is not None and type(user['deactivated']) is not bool):
        response.state,response.note='malformed','Hashnode public profile fields have unexpected types';return page
    fields={key:user[key] for key in ('id','username','name','tagline','location','dateJoined','deactivated','socialMediaLinks') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False);links=[];seen=set()
    for key in ('website','github','twitter','linkedin','instagram','stackoverflow','facebook','youtube'):
        value=social.get(key)
        if not isinstance(value,str) or not value.startswith(('http://','https://')):continue
        try:target=canonical(value)
        except ValueError:continue
        if target not in seen:
            links.append((target,json.dumps({'socialMediaLinks':{key:value}},ensure_ascii=False),True));seen.add(target)
    name=user.get('name') if isinstance(user.get('name'),str) and user['name'].strip() else user['username']
    return Page(url,response,name,description,links=links,raw=dict(reusable_handle=user['username'],account_quote=quotation),facts=public_facts(response,fields))


def bitbucket_identifier(value):
    if not isinstance(value,str):return None
    if ':' in value:
        prefix,identifier=value.split(':',1)
        if not re.fullmatch(r'[0-9]{1,12}',prefix):return None
        try:return 'account_id',prefix+':'+str(uuid.UUID(identifier))
        except (ValueError,AttributeError):return None
    try:return 'uuid',str(uuid.UUID(value))
    except (ValueError,AttributeError):return None


async def dockerhub_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(platform.endpoint(handle),api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Docker Hub user endpoint did not return an object';return page
    if not isinstance(user.get('username'),str) or user['username'].casefold()!=handle.casefold() or user.get('type')!='User':
        response.state,response.note='unknown','Docker Hub returned a different username or a non-user namespace';return page
    fields={key:user[key] for key in ('id','uuid','username','type','full_name','company','location','date_joined','profile_url') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('full_name') if isinstance(user.get('full_name'),str) and user['full_name'].strip() else user['username']
    links=[];website=user.get('profile_url')
    if isinstance(website,str) and website.startswith(('https://','http://')):
        links.append((website,json.dumps({'profile_url':website},ensure_ascii=False),True))
    return Page(url,response,name,quotation,links=links,raw=dict(reusable_handle=user['username'],account_quote=quotation),facts=public_facts(response,fields))


async def twitch_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE
    response=await providers.net.async_get(platform.endpoint(handle),api=True)
    page=Page(url,response)
    if response.state!='ok':
        if response.status==401:response.note='BLOCKED-AUTH: Twitch rejected the access token or Client-ID'
        if response.status in (404,410) and response.state=='absent':
            response.state,response.note='unknown','Twitch API route unavailable; this status does not establish user-account absence'
        return page
    payload=response.json()
    if response.state!='ok':return page
    users=payload.get('data') if isinstance(payload,dict) else None
    if not isinstance(users,list):
        response.state,response.note='malformed','Twitch user endpoint has no data array';return page
    if not users:
        response.state,response.note='unknown','Twitch returned no visible user; deleted and suspended accounts are also omitted';return page
    if len(users)!=1 or not isinstance(users[0],dict):
        response.state,response.note='unknown','Twitch single-login lookup returned an ambiguous response';return page
    user=users[0]
    if not isinstance(user.get('login'),str) or user['login'].casefold()!=handle.casefold() or not isinstance(user.get('id'),str) or not re.fullmatch(r'[0-9]{1,30}',user['id']):
        response.state,response.note='unknown','Twitch response did not bind the requested login and user ID';return page
    description=user.get('description','')
    if not isinstance(description,str):
        response.state,response.note='malformed','Twitch user description is not text';return page
    fields={key:user[key] for key in ('id','login','display_name','type','broadcaster_type','description','created_at') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('display_name') if isinstance(user.get('display_name'),str) and user['display_name'].strip() else user['login']
    links=[(target,target,False) for target in URL_RE.findall(description)][:100]
    return Page(url,response,name,description,links=links,raw=dict(reusable_handle=user['login'],account_quote=quotation),facts=public_facts(response,fields))


async def bitbucket_profile(providers,platform,url,handle):
    from .providers import Page
    from .net import Response
    from .model import now
    from urllib.parse import quote
    selected=bitbucket_identifier(handle)
    parsed=urlsplit(url)
    if selected is None or parsed.hostname!='api.bitbucket.org':
        if parsed.hostname in ('bitbucket.org','www.bitbucket.org') and parsed.path.count('/')<=2:
            response=await providers.net.async_get(url)
            if response.state in ('ok','absent'):
                response.state,response.note='unknown','Legacy Bitbucket slug is not a unique user ID; page status does not establish user-account absence'
        else:response=Response(url,0,'',{},now(),'unknown','BLOCKED-IDENTIFIER: Bitbucket requires a UUID or Atlassian account ID')
        return Page(url,response)
    if parsed.hostname=='api.bitbucket.org' and not parsed.path.startswith('/2.0/users/'):
        return Page(url,Response(url,0,'',{},now(),'unknown','BLOCKED-IDENTIFIER: Unsupported Bitbucket API profile route'))
    response=await providers.net.async_get('https://api.bitbucket.org/2.0/users/'+quote(handle,safe=''),api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Bitbucket user endpoint did not return an object';return page
    if user.get('type')!='user' or bitbucket_identifier(user.get(selected[0]))!=selected:
        response.state,response.note='unknown','Bitbucket returned a different account ID or a non-user object';return page
    fields={key:user[key] for key in ('type','uuid','account_id','nickname','display_name','created_on','location','website') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('display_name')
    if not isinstance(name,str) or not name.strip():name=handle
    links=[]
    website=user.get('website')
    if isinstance(website,str) and website.startswith(('http://','https://')):
        links.append((website,json.dumps({'website':website},ensure_ascii=False),True))
    return Page(url,response,name,quotation,links=links,raw=dict(account_id=handle,account_quote=quotation),
        facts=public_facts(response,fields))


async def vimeo_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE
    from .net import Response
    from .model import now
    parsed=urlsplit(url)
    valid_route=(parsed.hostname=='api.vimeo.com' and parsed.path.rstrip('/')=='/users/'+handle) or (
        parsed.hostname in ('vimeo.com','www.vimeo.com') and parsed.path.rstrip('/')=='/user'+handle)
    if not valid_route or not re.fullmatch(r'[0-9]{1,20}',handle):
        return Page(url,Response(url,0,'',{},now(),'unknown','BLOCKED-IDENTIFIER: Vimeo requires a user URI; video IDs and arbitrary slugs are not user IDs'))
    endpoint='https://api.vimeo.com/users/'+handle+'?fields=uri,name,bio,link,created_time'
    response=await providers.net.async_get(endpoint,api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Vimeo user endpoint did not return an object';return page
    if user.get('uri')!='/users/'+handle:
        response.state,response.note='unknown','Vimeo response URI did not match the requested user ID';return page
    fields={key:user[key] for key in ('uri','name','bio','link','created_time') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('name') if isinstance(user.get('name'),str) and user['name'].strip() else user['uri']
    bio=user.get('bio') if isinstance(user.get('bio'),str) else ''
    links=[]
    published=user.get('link')
    if isinstance(published,str):
        try:
            target=urlsplit(published)
            if target.scheme=='https' and target.hostname in ('vimeo.com','www.vimeo.com') and not target.username and not target.password:
                links.append((published,json.dumps({'link':published},ensure_ascii=False),True))
        except ValueError:pass
    links.extend((target,target,False) for target in URL_RE.findall(bio) if target not in {link[0] for link in links})
    return Page(url,response,name,bio,links=links[:100],raw=dict(account_id=handle,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('uri','name','created_time','link')}))


class BoundMetadata(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.urls=[];self.usernames=[];self.kind='';self.quotes=[];self.fields={}
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='link' and 'canonical' in attrs.get('rel','').split():
            self.urls.append(attrs.get('href',''));self.quotes.append(self.get_starttag_text())
        if tag=='meta':
            key=attrs.get('property',attrs.get('name','')).lower()
            self.fields[key]=attrs.get('content','')
            if key=='og:url':
                self.urls.append(attrs.get('content',''));self.quotes.append(self.get_starttag_text())
            if key in ('profile:username','username'):
                self.usernames.append(attrs.get('content',''));self.quotes.append(self.get_starttag_text())
            if key=='og:type':self.kind=attrs.get('content','')


class TelegramPreview(HTMLParser):
    """Read only visible, platform-specific preview fields, not page navigation."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.fields={};self.meta={};self.duplicates=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='meta':
            key=attrs.get('property',attrs.get('name',''))
            if key in ('al:ios:url','al:android:url') and key in self.meta:self.duplicates=True
            self.meta[key]=attrs.get('content','')
        if tag in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):return
        selected=set(attrs.get('class','').split()) & {'tgme_page_title','tgme_page_extra','tgme_page_description'}
        for key in selected:
            if key in self.fields:self.duplicates=True
            self.fields[key]=''
        self.stack.append((tag,selected))
    def handle_endtag(self,tag):
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0]==tag:
                del self.stack[index:];break
    def handle_data(self,data):
        if any(tag in ('script','style','noscript') for tag,_ in self.stack):return
        for _,keys in self.stack:
            for key in keys:self.fields[key]+=data


async def telegram_profile(providers,platform,url,handle):
    from urllib.parse import parse_qs
    from .providers import Page,URL_RE
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    if 'text/html' not in response.headers.get('content-type',''):
        response.state,response.note='unknown','Telegram preview is not HTML';return page
    parser=TelegramPreview()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Telegram preview could not be parsed';return page
    title=parser.fields.get('tgme_page_title','').strip()
    username=parser.fields.get('tgme_page_extra','').strip()
    deep_links=[parser.meta[key] for key in ('al:ios:url','al:android:url') if key in parser.meta]
    def bound_deep_link(value):
        parsed=urlsplit(value)
        domains=parse_qs(parsed.query).get('domain',[])
        return parsed.scheme=='tg' and parsed.netloc=='resolve' and not parsed.path and len(domains)==1 and domains[0].casefold()==handle.casefold()
    try:bound=bool(deep_links) and all(bound_deep_link(value) for value in deep_links)
    except ValueError:bound=False
    resolved=platform.match(response.resolved_url or url)
    generic=title.casefold() in ('telegram','@'+handle.casefold(),'contact @'+handle.casefold(),'telegram: contact @'+handle.casefold())
    if parser.duplicates or not bound or not resolved or resolved.casefold()!=handle.casefold() or username.casefold()!='@'+handle.casefold() or not title or generic:
        response.state,response.note='unknown','Telegram preview is not uniquely bound to the requested public username; generic contact pages and channel/group previews are unresolved';return page
    description=parser.fields.get('tgme_page_description','').strip()
    fields=dict(title=title,username=username,app_url=deep_links[0],description=description,profile_type='public_username_preview')
    quotation=json.dumps(fields,ensure_ascii=False)
    links=[(target,target,False) for target in URL_RE.findall(description)][:100]
    return Page(url,response,title,description,links=links,raw=dict(reusable_handle=handle,account_quote=quotation),facts=public_facts(response,fields))


class BandcampFanData(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.records=[];self.containers=0;self.invalid=False
    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if values.get('id')!='pagedata':return
        self.containers+=1
        try:record=json.loads(values.get('data-blob',''))
        except (ValueError,TypeError,RecursionError):self.invalid=True;return
        if isinstance(record,dict) and isinstance(record.get('fan_data'),dict):self.records.append(record['fan_data'])
        else:self.invalid=True


async def bandcamp_profile(providers,platform,url,handle):
    from urllib.parse import parse_qs
    from .providers import Page,ProfileHTML,URL_RE
    fan_request=(urlsplit(url).hostname or '').removeprefix('www.')=='bandcamp.com'
    namespace='fan_profile' if fan_request else 'artist_storefront'
    response=await providers.net.async_get(url)
    page=Page(url,response,raw=dict(profile_type=namespace))
    if response.state!='ok':return page
    resolved=urlsplit(response.resolved_url or url)
    if not fan_request and resolved.hostname=='bandcamp.com' and resolved.path.rstrip('/')=='/signup' and parse_qs(resolved.query).get('new_domain')==[handle]:
        response.state,response.note='unknown','Bandcamp artist URL redirects to a signup page; no artist profile observed and no conclusion about fan-account absence';return page
    if 'text/html' not in response.headers.get('content-type',''):
        response.state,response.note='unknown','Bandcamp profile page is not HTML';return page
    metadata=BoundMetadata();content=ProfileHTML(response.resolved_url or url)
    try:
        metadata.feed(response.body)
        if not fan_request:content.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Bandcamp artist metadata could not be parsed';return page
    def matches(value):
        if not isinstance(value,str):return False
        actual=platform.match(value)
        try:is_fan=(urlsplit(value).hostname or '').removeprefix('www.')=='bandcamp.com'
        except ValueError:return False
        return actual is not None and actual.casefold()==handle.casefold() and is_fan==fan_request
    if fan_request:
        fan_parser=BandcampFanData()
        try:fan_parser.feed(response.body)
        except (ValueError,AssertionError):
            response.state,response.note='malformed','Bandcamp fan data could not be parsed';return page
        if fan_parser.invalid or fan_parser.containers!=1 or len(fan_parser.records)!=1:
            response.state,response.note='unknown','Bandcamp response lacks one valid fan-data container';return page
        fan=fan_parser.records[0]
        if not isinstance(fan.get('username'),str) or fan['username'].casefold()!=handle.casefold() or type(fan.get('fan_id')) is not int or fan['fan_id']<=0:
            response.state,response.note='unknown','Bandcamp fan ID or username did not bind the requested profile';return page
        if not matches(response.resolved_url or url) or not metadata.urls or not all(matches(value) for value in metadata.urls) or not matches(fan.get('trackpipe_url','')):
            response.state,response.note='unknown','Bandcamp fan profile URL, canonical metadata or self URL did not bind';return page
        for key in ('name','bio','location','website_url'):
            if fan.get(key) is not None and (not isinstance(fan[key],str) or len(fan[key])>10000):
                response.state,response.note='malformed','Bandcamp fan public text field has an invalid type or size';return page
        fields={key:fan[key] for key in ('fan_id','username','name','bio','location','website_url','trackpipe_url') if key in fan}
        quotation=json.dumps(dict(profile_type=namespace,fan_data=fields),ensure_ascii=False)
        bio=fan.get('bio') or '';website=fan.get('website_url');links=[]
        # Bandcamp explicitly permits a favourite site here; it is not proof
        # that the fan owns the published website or every profile mentioned.
        if _public_url(website):links.append((website,json.dumps({'website_url':website},ensure_ascii=False),False))
        links.extend((target,json.dumps({'bio':bio},ensure_ascii=False),False) for target in URL_RE.findall(bio)
                     if _public_url(target) and target not in {link[0] for link in links})
        return Page(url,response,(fan.get('name') or '').strip() or fan['username'],bio,links=links[:100],
            raw=dict(profile_type=namespace,account_id=str(fan['fan_id']),reusable_handle=fan['username'],account_quote=quotation),
            facts=public_facts(response,fields))
    name=metadata.fields.get('og:title','').strip()
    bound=bool(metadata.urls) and all(matches(value) for value in metadata.urls)
    if not matches(response.resolved_url or url) or not bound or not name or name.casefold() in ('bandcamp','sign up','log in'):
        response.state,response.note='unknown','Bandcamp artist metadata did not bind the requested storefront; fan profiles use a different namespace';return page
    description=metadata.fields.get('og:description','')
    fields={key:metadata.fields[key] for key in ('og:title','og:url','og:description','og:type') if key in metadata.fields}
    quotation=json.dumps(dict(metadata=fields,canonical=metadata.urls,profile_type='artist_storefront'),ensure_ascii=False)
    # Ordinary storefront/footer links are not claims by its owner.
    links=[link for link in content.links if link[2]][:100]
    return Page(url,response,name,description,links=links,raw=dict(profile_type=namespace,reusable_handle=handle,account_quote=quotation),facts=public_facts(response,fields))


async def lobsters_profile(providers,platform,url,handle):
    """Read the public users#show JSON contract without bypassing robots policy."""
    from .providers import Page,ProfileHTML,URL_RE,EMAIL_RE
    from datetime import datetime
    response=await providers.net.async_get(platform.endpoint(handle))
    page=Page(url,response)
    if response.status in (404,410):
        response.state,response.note='unknown','Lobsters JSON lookup unavailable; no validated account-absence response';return page
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Lobsters response is not a public user object';return page
    username=user.get('username')
    if not isinstance(username,str) or not re.fullmatch(platform.handle_pattern,username) or username.casefold()!=handle.casefold():
        response.state,response.note='unknown','Lobsters returned username does not match the requested account';return page
    created=user.get('created_at')
    try:
        if not isinstance(created,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})',created):raise ValueError('Invalid timestamp')
        if datetime.fromisoformat(created.replace('Z','+00:00')).utcoffset() is None:raise ValueError('Missing offset')
    except ValueError:
        response.state,response.note='malformed','Lobsters user lacks a valid creation timestamp';return page
    if any(type(user.get(key)) is not bool for key in ('is_admin','is_moderator')) or ('karma' in user and type(user['karma']) is not int):
        response.state,response.note='malformed','Lobsters public flags or karma have invalid types';return page
    for key in ('about','homepage','github_username','mastodon_username'):
        if user.get(key) is not None and (not isinstance(user[key],str) or len(user[key])>100000):
            response.state,response.note='malformed','Lobsters public text field has an invalid type or size';return page
    fields={key:user[key] for key in ('username','created_at','is_admin','is_moderator','karma','about','homepage','github_username','mastodon_username') if key in user}
    about=user.get('about') or ''
    parser=ProfileHTML(url)
    try:parser.feed(about)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Lobsters about HTML could not be parsed';return page
    links=[]
    homepage=user.get('homepage')
    if _public_url(homepage):links.append((homepage,json.dumps({'homepage':homepage},ensure_ascii=False),True))
    github=user.get('github_username')
    if github:
        if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?',github):
            response.state,response.note='malformed','Lobsters GitHub username is not valid; no destination invented';return page
        links.append(('https://github.com/'+github,json.dumps({'github_username':github},ensure_ascii=False),True))
    mastodon=user.get('mastodon_username')
    unresolved=[]
    if mastodon:
        # The public serializer does not include mastodon_instance. Bare names
        # cannot select a server, even though the account may have linked one.
        label=r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
        qualified=re.fullmatch(r'@?([A-Za-z0-9_]{1,64})@('+label+r'(?:\.'+label+r')+)',mastodon)
        if qualified and not qualified[2].rsplit('.',1)[-1].isdigit():
            target='https://'+qualified[2].lower()+'/@'+qualified[1]
            links.append((target,json.dumps({'mastodon_username':mastodon},ensure_ascii=False),True))
        else:
            unresolved.append(dict(service='mastodon',published_username=mastodon,
                reason='Public user response lacks an unambiguous Mastodon instance; no server was guessed'))
    text=' '.join(parser.words)
    for target,quotation,*_ in parser.links:
        if _public_url(target) and target not in {link[0] for link in links}:
            links.append((target,quotation,False))
    for target in URL_RE.findall(text):
        if _public_url(target) and target not in {link[0] for link in links}:links.append((target,target,False))
    if unresolved:response.note='Public Mastodon username retained without a target URL: the instance is missing'
    return Page(url,response,username,text,links=links[:100],emails=sorted(set(EMAIL_RE.findall(text)))[:5],
        raw=dict(registry_platform=platform.id,reusable_handle=username,account_quote=json.dumps(fields,ensure_ascii=False),
                 unresolved_connections=unresolved,connection_verification='Published API fields; no per-response verification flag or immutable external account ID'),
        facts=public_facts(response,{key:user.get(key) for key in ('username','created_at','is_admin','is_moderator','karma','homepage','github_username','mastodon_username')}))


async def medium_rss_profile(providers,platform,url,handle):
    """Read Medium's documented profile feed; article references are not accounts."""
    from .providers import Page,ProfileHTML,URL_RE
    from .model import canonical,digest
    import xml.etree.ElementTree as ET
    endpoint=platform.endpoint(handle)
    response=await providers.net.async_get(endpoint)
    page=Page(url,response)
    if response.status in (404,410):
        response.state,response.note='unknown','Medium feed unavailable; an absent feed does not establish profile absence'
        return page
    if response.state!='ok':return page
    if any(token in response.body.upper() for token in ('<!DOCTYPE','<!ENTITY')):
        response.state,response.note='malformed','Medium feed contains a prohibited XML document or entity declaration';return page
    try:document=ET.fromstring(response.body)
    except (ET.ParseError,ValueError):
        response.state,response.note='malformed','Medium feed is not valid XML';return page
    channels=document.findall('channel')
    if document.tag!='rss' or len(channels)!=1:
        response.state,response.note='unknown','Medium response is not a unique RSS profile channel';return page
    channel=channels[0]
    def bound(value,feed=False):
        if not _public_url(value):return False
        parsed=urlsplit(value)
        if parsed.hostname==handle.casefold()+'.medium.com':
            return parsed.path.rstrip('/')==('/feed' if feed else '')
        if parsed.hostname not in ('medium.com','www.medium.com'):return False
        if feed:return parsed.path.rstrip('/').casefold() in ('/feed/@'+handle.casefold(),'/@'+handle.casefold()+'/feed')
        return (platform.match(value) or '').casefold()==handle.casefold()
    titles=channel.findall('title');links=channel.findall('link')
    title=(titles[0].text or '').strip() if len(titles)==1 else ''
    profile=(links[0].text or '').strip() if len(links)==1 else ''
    named=re.fullmatch(r'Stories by (.+) on Medium',title)
    self_links=[element.get('href','') for element in channel.findall('{http://www.w3.org/2005/Atom}link') if element.get('rel')=='self']
    if not named or not 0<len(named[1].strip())<=300 or not bound(profile) or not bound(response.resolved_url or endpoint,True) or not any(bound(link,True) for link in self_links):
        response.state,response.note='unknown','Medium RSS title, profile link, self link or resolved feed did not bind the requested author';return page
    fields=dict(title=title,link=profile,self_link=next(link for link in self_links if bound(link,True)))
    description=channel.findtext('description') or ''
    if len(description)>10000:
        response.state,response.note='malformed','Medium channel description exceeds the parser limit';return page
    if description:fields['description']=description
    updated=channel.findtext('lastBuildDate')
    if updated:fields['lastBuildDate']=updated
    parser=ProfileHTML(profile);parser.feed(description)
    resources=[];seen=set();items=channel.findall('item');skipped=0
    for item in items[:20]:
        item_links=item.findall('link');item_titles=item.findall('title')
        target=(item_links[0].text or '').strip() if len(item_links)==1 else ''
        item_title=(item_titles[0].text or '').strip() if len(item_titles)==1 else ''
        if not _public_url(target) or not 0<len(item_title)<=1000:
            skipped+=1;continue
        parsed=urlsplit(target);parts=parsed.path.strip('/').split('/')
        on_medium=(parsed.hostname in ('medium.com','www.medium.com') and len(parts)>=2) or (
            parsed.hostname==handle.casefold()+'.medium.com' and len(parts)>=1 and bool(parts[0]))
        if not on_medium or not re.search(r'-[a-fA-F0-9]{12}$',parts[-1]):
            skipped+=1;continue
        original_target=target
        try:target=canonical(target)
        except (ValueError,TypeError):skipped+=1;continue
        if target in seen:continue
        seen.add(target)
        metadata=dict(title=item_title,link=original_target)
        for tag,key in (('pubDate','pubDate'),('{http://purl.org/dc/elements/1.1/}creator','creator')):
            value=item.findtext(tag)
            if value and len(value)<=1000:metadata[key]=value
        resource=dict(url=target,title=item_title,quote=json.dumps(metadata,ensure_ascii=False))
        content=item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded') or item.findtext('description') or ''
        if content:
            # Feed bodies are documents, not profile biography. Even rel=me or
            # "my account" inside an article is retained as an uncertain reference.
            resource['embedded_content_hash']=digest(content.encode('utf-8'))
            resource['embedded_content_truncated']=len(content)>500000
            article=ProfileHTML(original_target);article.feed(content[:500000])
            outbound={}
            for link in article.links:
                if _public_url(link[0]):outbound.setdefault(link[0],dict(url=link[0],quote=link[1],ownership_claim=False))
            for word in article.words:
                for value in URL_RE.findall(word):
                    value=value.rstrip('.,;:!?)')
                    if _public_url(value):outbound.setdefault(value,dict(url=value,quote=word,ownership_claim=False))
            resource.update(embedded_text=' '.join(article.words),published_links=list(outbound.values()),
                            creator_matches_channel=metadata.get('creator','').casefold()==named[1].strip().casefold())
        resources.append(resource)
    response.note='Bound Medium profile RSS; article bodies and links retained as document references, not biography or ownership verification'
    return Page(url,response,named[1].strip(),' '.join(parser.words),links=[],emails=[],
        raw=dict(registry_platform=platform.id,reusable_handle=handle,account_quote=json.dumps(fields,ensure_ascii=False),
                 content_kind='medium_rss_profile',published_resources=resources,rss_item_count=len(items),
                 rss_items_skipped=skipped,rss_items_truncated=len(items)>20),
        facts=public_facts(response,{'rss_title':title,'rss_profile_url':profile,'rss_last_build_date':updated}))


async def orcid_profile(providers,platform,url,handle):
    """Read public person fields bound to an explicit ORCID, never a guessed name."""
    from .providers import Page
    from .net import Response
    from .model import now
    endpoint=platform.endpoint(handle)
    digits=handle.replace('-','')
    total=0
    if re.fullmatch(r'[0-9]{15}[0-9X]',digits):
        for digit in digits[:15]:total=(total+int(digit))*2
        check=(12-total%11)%11
        valid=digits[-1]==('X' if check==10 else str(check))
    else:valid=False
    if not valid:
        response=providers.net.log(Response(endpoint,0,'',{},now(),'unknown','Invalid ORCID checksum; no request sent'))
        return Page(url,response)
    response=await providers.net.async_get(endpoint,api=True)
    page=Page(url,response)
    if response.state!='ok':
        if response.status in (404,410):
            response.state,response.note='unknown','ORCID public record unavailable; no account-absence conclusion'
        return page
    if (response.resolved_url or endpoint)!=endpoint:
        response.state,response.note='unknown','ORCID API redirected away from the requested person endpoint';return page
    person=response.json()
    if not isinstance(person,dict):
        response.state,response.note='malformed','ORCID person response is not an object';return page
    if person.get('path')!='/'+handle+'/person':
        response.state,response.note='unknown','ORCID person path does not bind the requested ID';return page
    try:
        def public_block(key):
            block=person.get(key)
            if block is None:return {}
            if not isinstance(block,dict):raise ValueError(key+' must be an object')
            return block if block.get('visibility','').lower()=='public' else {}
        def text_value(block,key,nested=True):
            value=block.get(key)
            if value is None:return ''
            if nested:
                if not isinstance(value,dict):raise ValueError(key+' must contain a value')
                value=value.get('value')
            if value is None:return ''
            if not isinstance(value,str) or len(value)>10000:raise ValueError(key+' must be bounded text')
            return value
        names=public_block('name');biography=public_block('biography')
        given=text_value(names,'given-names');family=text_value(names,'family-name')
        credit=text_value(names,'credit-name');bio=text_value(biography,'content',False)
        fields={'orcid':handle,'given_names':given,'family_name':family,'credit_name':credit,'biography':bio}
        container=person.get('researcher-urls') or {}
        if not isinstance(container,dict):raise ValueError('researcher-urls must be an object')
        entries=container.get('researcher-url',[])
        if not isinstance(entries,list) or len(entries)>1000:raise ValueError('researcher-url must be a bounded list')
        links=[];seen=set()
        for entry in entries:
            if not isinstance(entry,dict):raise ValueError('researcher-url entry must be an object')
            if entry.get('visibility')!='public':continue
            target=text_value(entry,'url');label=text_value(entry,'url-name',False)
            if not _public_url(target) or target in seen:continue
            seen.add(target)
            quote=json.dumps({'url':entry['url'],'url-name':label,'source':entry.get('source')},ensure_ascii=False)
            links.append((target,quote,False))
    except (ValueError,TypeError,AttributeError) as exc:
        response.state,response.note='malformed','Invalid ORCID public person fields: '+str(exc);return page
    return Page(url,response,credit or ' '.join(part for part in (given,family) if part),bio,
                links=links,raw=dict(account_id=handle,registry_platform=platform.id,
                account_quote=json.dumps(fields,ensure_ascii=False),reusable_handle='',
                identity_claim=False),facts=public_facts(response,fields))


async def npm_maintainer(providers,platform,url,handle):
    """Look for an exact maintainer in npm's public package-search records.

    A search with no match cannot prove that an npm account does not exist.
    The registry response identifies a maintainer, not the human behind it.
    """
    from .providers import Page
    response=await providers.net.async_get(platform.endpoint(handle),api=True)
    page=Page(url,response,raw={'account_quote':'','quote_format':'parsed provider fields','profile_fetch_confirmed':False})
    if response.state!='ok':
        if response.state=='absent':
            response.state,response.note='unknown','npm search endpoint unavailable; account existence unresolved'
        return page
    try:payload=json.loads(response.body)
    except (ValueError,TypeError):
        response.state,response.note='malformed','npm search response is not valid JSON';return page
    if not isinstance(payload,dict) or not isinstance(payload.get('objects'),list):
        response.state,response.note='malformed','npm search response lacks the objects list';return page
    for item in payload['objects']:
        if not isinstance(item,dict) or not isinstance(item.get('package'),dict):
            response.state,response.note='malformed','npm search contains an invalid package';return page
        package=item['package'];maintainers=package.get('maintainers')
        if not isinstance(package.get('name'),str) or not isinstance(maintainers,list):
            response.state,response.note='malformed','npm search contains invalid package fields';return page
        for maintainer in maintainers:
            if not isinstance(maintainer,dict) or not isinstance(maintainer.get('username'),str):
                response.state,response.note='malformed','npm search contains an invalid maintainer';return page
            username=maintainer['username']
            if username.casefold()!=handle.casefold():continue
            fields={'package':package['name'],'maintainer_username':username}
            response.note='Exact npm maintainer found in public package search; profile page was not fetched'
            return Page(url,response,username,raw=dict(registry_platform=platform.id,
                account_quote=json.dumps(fields,ensure_ascii=False),quote_format='parsed provider fields',
                profile_fetch_confirmed=False,identity_claim=False),facts=public_facts(response,fields))
    response.state,response.note='unknown','No exact maintainer in returned packages; account existence unresolved'
    return page


async def public_html(providers,platform,url,handle):
    from .model import canonical as normalize_identity
    page=await providers._async_html_profile(url)
    if page.response.state!='ok':return page
    parser=BoundMetadata()
    try:parser.feed(page.response.body)
    except (ValueError,AssertionError):
        page.response.state='malformed';page.response.note='Public profile metadata could not be parsed';return page
    equal=lambda value:value==handle if platform.case_sensitive else value.casefold()==handle.casefold()
    username=bool(parser.usernames) and all(equal(value) for value in parser.usernames)
    # Some profile pages expose the account handle as visible text rather
    # than profile:username metadata. Opt in via the registry and require a
    # unique visible value plus an explicitly profile-typed, bound URL.
    username_class=platform.options.get('profile_username_class')
    if not username and username_class and parser.kind.casefold()=='profile':
        class UsernameText(HTMLParser):
            def __init__(self):super().__init__(convert_charrefs=True);self.depth=0;self.values=[]
            def handle_starttag(self,tag,attrs):
                if self.depth:self.depth+=1
                elif username_class in dict(attrs).get('class','').split():self.depth=1;self.values.append('')
            def handle_endtag(self,tag):
                if self.depth:self.depth-=1
            def handle_data(self,data):
                if self.depth:self.values[-1]+=data
        visible=UsernameText()
        try:visible.feed(page.response.body)
        except (ValueError,AssertionError):pass
        if len(visible.values)==1:
            value=re.split(r'[\s·]',visible.values[0].strip(),maxsplit=1)[0].lstrip('@')
            username=bool(value) and equal(value)
    def bound(target):
        try:return platform.match(normalize_identity(target))
        except (ValueError,TypeError):return None
    canonical=bool(parser.urls) and all(bound(target) is not None and equal(bound(target)) for target in parser.urls)
    title_match=bool(re.search(r'(?<![\w.-])'+re.escape(handle)+r'(?![\w.-])',page.name,re.I))
    error_title=bool(re.search(r'\b(not found|does not exist|sign in|log in|access denied|client challenge)\b',page.name,re.I))
    resolved=urlsplit(page.response.resolved_url or url)
    bound_resolution=bound(resolved.geturl())
    conflicting=(bool(parser.usernames) and not username) or (bool(parser.urls) and not canonical)
    if conflicting or error_title or not bound_resolution or not equal(bound_resolution) or (not username and not (canonical and title_match)):
        page.response.state='unknown';page.response.note='HTML retrieved, but account-bound metadata did not confirm the requested handle'
    # Full-page text includes navigation, suggested accounts and shared footers.
    # Keep the receipt, but do not attribute that text or its email addresses to
    # this account. A dedicated adapter must establish biographical field scope.
    metadata={key:parser.fields[key] for key in ('og:title','og:description','description') if parser.fields.get(key)}
    page.text='\n'.join(metadata.values())[:10000]
    page.emails=[]
    page.facts=public_facts(page.response,metadata) if page.response.state=='ok' else []
    page.raw=dict(page.raw,reusable_handle=handle,registry_platform=platform.id,
                  context_is_biographical=False,
                  account_quote=('\n'.join(parser.quotes)+'\n'+json.dumps(metadata,ensure_ascii=False)).strip()[:10000])
    # A hosted profile contains the platform's own navigation/social accounts.
    # Generic HTML cannot bind ordinary anchors to the profile owner. Preserve
    # explicit rel=me/self-labelled or account-bound structured claims only.
    page.links=[link for link in page.links if link[2]]
    return page


class StructuredProfileHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.documents=[];self.collect=False;self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script':
            self.collect=dict(attrs).get('type','').lower().split(';')[0]=='application/ld+json';self.parts=[]
    def handle_data(self,data):
        if self.collect:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.collect:
            try:self.documents.append(json.loads(''.join(self.parts)))
            except (ValueError,RecursionError):pass
            self.collect=False;self.parts=[]


def _platform_url_bound(platform,value,handle):
    from .model import canonical
    if not isinstance(value,str):return False
    try:actual=platform.match(canonical(value))
    except ValueError:return False
    return actual is not None and (actual==handle if platform.case_sensitive else actual.casefold()==handle.casefold())


def _declared_same_as(person,base):
    from urllib.parse import urljoin
    from .model import canonical
    values=person.get('sameAs',[])
    if isinstance(values,(str,dict)):values=[values]
    if not isinstance(values,list):return []
    links=[];seen=set()
    for value in values[:100]:
        reference=value.get('@id') if isinstance(value,dict) else value
        if not isinstance(reference,str):continue
        try:target=canonical(urljoin(base,reference))
        except (ValueError,TypeError):continue
        if target not in seen:
            links.append((target,json.dumps({'sameAs':value},ensure_ascii=False),True));seen.add(target)
    return links


async def substack_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=StructuredProfileHTML()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Substack profile JSON-LD could not be parsed';return page
    matches=[doc for doc in parser.documents if isinstance(doc,dict) and doc.get('@type')=='Person' and
        _platform_url_bound(platform,doc.get('url'),handle) and isinstance(doc.get('name'),str) and doc['name'].strip()]
    if not _platform_url_bound(platform,response.resolved_url or url,handle) or len(matches)!=1:
        response.state,response.note='unknown','Substack requires one Person bound to the requested profile; publishers, article authors and ambiguous people are unresolved';return page
    person=matches[0]
    fields={key:person[key] for key in ('@type','url','name','description','jobTitle','sameAs') if key in person}
    description=person.get('description') if isinstance(person.get('description'),str) else ''
    quotation=json.dumps(fields,ensure_ascii=False)
    links=_declared_same_as(person,url)
    return Page(url,response,person['name'],description,links=links,raw=dict(reusable_handle=handle,account_quote=quotation),facts=public_facts(response,fields))


async def aboutme_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=StructuredProfileHTML()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','About.me profile JSON-LD could not be parsed';return page
    matches=[]
    for doc in parser.documents:
        if not isinstance(doc,dict) or doc.get('@type')!='ProfilePage' or not _platform_url_bound(platform,doc.get('url'),handle):continue
        person=doc.get('mainEntity')
        if isinstance(person,dict) and isinstance(person.get('url'),str) and platform.match(person['url']) is not None and not _platform_url_bound(platform,person['url'],handle):continue
        if isinstance(person,dict) and person.get('@type')=='Person' and isinstance(person.get('name'),str) and person['name'].strip():matches.append((doc,person))
    if not _platform_url_bound(platform,response.resolved_url or url,handle) or len(matches)!=1:
        response.state,response.note='unknown','About.me requires one URL-bound ProfilePage with a Person mainEntity';return page
    doc,person=matches[0]
    fields={key:person[key] for key in ('@type','name','description','sameAs') if key in person}
    fields['profile_url']=doc['url']
    description=person.get('description') if isinstance(person.get('description'),str) else ''
    quotation=json.dumps(fields,ensure_ascii=False)
    return Page(url,response,person['name'],description,links=_declared_same_as(person,url),raw=dict(reusable_handle=handle,account_quote=quotation),facts=public_facts(response,fields))


async def behance_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=StructuredProfileHTML()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Behance profile JSON-LD could not be parsed';return page
    matches=[doc for doc in parser.documents if isinstance(doc,dict) and doc.get('@type')=='Person' and
        _platform_url_bound(platform,doc.get('url'),handle) and isinstance(doc.get('name'),str) and doc['name'].strip()]
    if not _platform_url_bound(platform,response.resolved_url or url,handle) or len(matches)!=1:
        response.state,response.note='unknown','Behance requires one Person bound to the requested account; project authors and duplicate profiles are unresolved';return page
    person=matches[0]
    fields={key:person[key] for key in ('@type','url','name','description','jobTitle','identifier','sameAs') if key in person}
    description=person.get('description') if isinstance(person.get('description'),str) else ''
    quotation=json.dumps(fields,ensure_ascii=False)
    return Page(url,response,person['name'],description,links=_declared_same_as(person,url),raw=dict(reusable_handle=handle,account_quote=quotation),facts=public_facts(response,fields))


async def kaggle_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=BoundMetadata()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state='malformed';response.note='Kaggle profile metadata could not be parsed';return page
    fields=parser.fields
    username=fields.get('og:username','')
    published=fields.get('og:url','')
    parsed=urlsplit(published)
    parts=parsed.path.strip('/').split('/')
    bound_url=parsed.scheme=='https' and parsed.hostname in ('kaggle.com','www.kaggle.com') and not parsed.username and not parsed.password and (
        parts==[handle] or parts==[handle,'competitions'])
    if username.casefold()!=handle.casefold() or not bound_url or fields.get('og:type')!='profile':
        response.state='unknown';response.note='Kaggle metadata did not bind the requested username and profile URL';return page
    name=fields.get('og:title','').strip()
    if not name:
        response.state='malformed';response.note='Kaggle account title is empty';return page
    values={key:fields[key] for key in ('og:username','og:url','og:title','og:description') if key in fields}
    quotation=json.dumps(values,ensure_ascii=False)
    # Site navigation is not the profile owner's linked-account list.
    return Page(url,response,name,fields.get('og:description',''),links=[],raw=dict(
        reusable_handle=username,account_quote=quotation,registry_platform=platform.id),facts=public_facts(response,values))


async def dribbble_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    parser=BoundMetadata()
    try:parser.feed(response.body)
    except (ValueError,AssertionError):
        response.state='malformed';response.note='Dribbble metadata could not be parsed';return page
    fields=parser.fields
    bound=any((platform.match(target) or '').casefold()==handle.casefold() for target in parser.urls)
    resolved=urlsplit(response.resolved_url or url)
    path=resolved.path.strip('/').split('/')
    account_route=platform.accepts_host(resolved.hostname) and path in ([handle],[handle,'collections'])
    name=fields.get('og:title','').strip()
    if not bound or not account_route or fields.get('og:type')!='profile' or not name or name.casefold()=='dribbble':
        response.state='unknown';response.note='Dribbble response lacks a bound profile-type account record';return page
    values={key:fields[key] for key in ('og:title','og:type','og:url','description') if key in fields}
    values['canonical_profile']=next(target for target in parser.urls if (platform.match(target) or '').casefold()==handle.casefold())
    quotation=json.dumps(values,ensure_ascii=False)
    return Page(url,response,name,fields.get('description',''),links=[],raw=dict(
        reusable_handle=handle,account_quote=quotation,registry_platform=platform.id),facts=public_facts(response,values))


async def rdap_domain(providers,platform,url,handle):
    """Read a bound RDAP domain object; registration data never proves ownership."""
    from .providers import Page
    from .net import Response
    from .model import now
    from datetime import datetime
    import ipaddress
    endpoint=platform.endpoint(handle) if isinstance(handle,str) else url
    domain=handle.lower() if isinstance(handle,str) else ''
    labels=domain.split('.')
    valid=(1<len(labels) and len(domain)<=253 and not labels[-1].isdigit() and
           all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',label) for label in labels))
    try:ipaddress.ip_address(domain);valid=False
    except ValueError:pass
    if not valid:
        return Page(url,Response(endpoint,0,'',{},now(),'unknown','RDAP requires a DNS domain, not a username, URL or IP address'))
    response=await providers.net.async_get(endpoint,api=True)
    page=Page(url,response)
    if response.status in (404,410):
        try:error=json.loads(response.body)
        except (ValueError,TypeError):error=None
        if response.status==404 and isinstance(error,dict) and type(error.get('errorCode')) is int and error['errorCode']==404:
            response.state,response.note='absent','RDAP returned no accessible domain object (404); this does not establish domain availability or ownership'
        else:
            response.state,response.note='unknown','No typed RDAP 404 domain response; no absence conclusion'
        return page
    if response.state!='ok':return page
    data=response.json()
    if response.state!='ok':return page
    if not isinstance(data,dict) or 'errorCode' in data:
        response.state,response.note='malformed','RDAP success response is not a domain object';return page
    if data.get('objectClassName')!='domain' or not isinstance(data.get('ldhName'),str) or data['ldhName'].lower().rstrip('.')!=domain:
        response.state,response.note='unknown','RDAP domain identifier or object class does not match the requested domain';return page
    selected={key:data[key] for key in ('objectClassName','ldhName','handle') if key in data}
    if 'handle' in selected and (not isinstance(selected['handle'],str) or not 0<len(selected['handle'])<=1000):
        response.state,response.note='malformed','RDAP domain handle is not valid text';return page
    statuses=data.get('status',[])
    events=data.get('events',[])
    if not isinstance(statuses,list) or len(statuses)>200 or any(not isinstance(s,str) or not 0<len(s)<=200 for s in statuses):
        response.state,response.note='malformed','RDAP domain status is not a bounded string list';return page
    if not isinstance(events,list) or len(events)>200:
        response.state,response.note='malformed','RDAP events are not a bounded list';return page
    parsed_events=[]
    for event in events:
        if not isinstance(event,dict) or not isinstance(event.get('eventAction'),str) or not 0<len(event['eventAction'])<=200 or not isinstance(event.get('eventDate'),str):
            response.state,response.note='malformed','RDAP event lacks an action or date';return page
        try:
            date=event['eventDate']
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})',date):raise ValueError('Not RFC3339')
            if datetime.fromisoformat(date.replace('Z','+00:00')).utcoffset() is None:raise ValueError('Missing offset')
        except ValueError:
            response.state,response.note='malformed','RDAP event date is not a valid RFC3339 timestamp';return page
        parsed_events.append({key:event[key] for key in ('eventAction','eventDate')})
    if 'status' in data:selected['status']=statuses
    if 'events' in data:selected['events']=parsed_events
    quotation=json.dumps(selected,ensure_ascii=False)
    response.note='Bound RDAP domain registration metadata; no owner identity or domain availability conclusion'
    return Page(url,response,data['ldhName'],quotation,links=[],emails=[],raw=dict(
        registry_platform=platform.id,object_kind='domain_registration',account_quote=quotation,
        context_is_biographical=False,identity_claim=False),
        facts=public_facts(response,{key:data.get(key) for key in ('objectClassName','ldhName','handle')}))


async def devto_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,EMAIL_RE
    from urllib.parse import urlencode
    response=await providers.net.async_get('https://dev.to/api/users/by_username?'+urlencode({'url':handle}),api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Dev.to user endpoint did not return an object';return page
    username=user.get('username')
    if not isinstance(username,str) or username.casefold()!=handle.casefold():
        response.state,response.note='unknown','Dev.to username does not match the requested account';return page
    fields={key:user[key] for key in ('id','username','name','summary','location','joined_at','website_url','github_username','twitter_username') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    summary=user.get('summary') if isinstance(user.get('summary'),str) else ''
    links=[]
    website=user.get('website_url')
    if isinstance(website,str) and website.startswith(('https://','http://')):
        links.append((website,json.dumps({'website_url':website},ensure_ascii=False),True))
    github=user.get('github_username')
    if isinstance(github,str) and re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?',github):
        links.append(('https://github.com/'+github,json.dumps({'github_username':github}),True))
    twitter=user.get('twitter_username')
    if isinstance(twitter,str) and re.fullmatch(r'[A-Za-z0-9_]{1,15}',twitter):
        links.append(('https://x.com/'+twitter,json.dumps({'twitter_username':twitter}),True))
    links.extend((target,target,False) for target in URL_RE.findall(summary) if target not in {link[0] for link in links})
    name=user.get('name') if isinstance(user.get('name'),str) and user['name'].strip() else username
    text=json.dumps({key:user[key] for key in ('summary','location','joined_at') if key in user},ensure_ascii=False)
    return Page(url,response,name,text,links=links[:100],emails=sorted(set(EMAIL_RE.findall(summary)))[:5],
        raw=dict(registry_platform=platform.id,reusable_handle=username,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('id','username','joined_at')}))


async def hackernews_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,EMAIL_RE,ProfileHTML
    from urllib.parse import quote
    response=await providers.net.async_get('https://hacker-news.firebaseio.com/v0/user/'+quote(handle,safe='')+'.json',api=True)
    page=Page(url,response)
    if response.status==200 and response.body.strip()=='null':
        # The official API exposes only users with public activity. A null
        # record cannot distinguish an unused account from a nonexistent one.
        # Reclassify the raw body even if an older cached verdict said absent.
        response.state,response.note='unknown','Hacker News API returned no public user record; users without public activity are not exposed, so account existence is unresolved';return page
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Hacker News user endpoint did not return an object or null';return page
    if user.get('id')!=handle:
        response.state,response.note='unknown','Hacker News account ID is case-sensitive and did not match';return page
    about=user.get('about','')
    if not isinstance(about,str):
        response.state,response.note='malformed','Hacker News about field is not HTML text';return page
    fields={key:user[key] for key in ('id','created','karma','about') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    parser=ProfileHTML(url)
    try:parser.feed(about)
    except (ValueError,AssertionError):
        response.state,response.note='malformed','Hacker News about HTML could not be parsed';return page
    # This HTML comes only from the bound user's about field, not site navigation.
    links=[(target,quote_text,False) for target,quote_text,*_ in parser.links if target.startswith(('https://','http://'))]
    text=' '.join(parser.words)
    links.extend((target,target,False) for target in URL_RE.findall(text) if target not in {link[0] for link in links})
    return Page(url,response,handle,text,links=links[:100],emails=sorted(set(EMAIL_RE.findall(text)))[:5],
        raw=dict(registry_platform=platform.id,reusable_handle=handle,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('id','created','karma')}))


async def chess_profile(providers,platform,url,handle):
    from .providers import Page
    from urllib.parse import quote
    response=await providers.net.async_get('https://api.chess.com/pub/player/'+quote(handle,safe=''),api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Chess.com player endpoint did not return an object';return page
    username=user.get('username')
    if not isinstance(username,str) or username.casefold()!=handle.casefold():
        response.state,response.note='unknown','Chess.com player username did not match the requested handle';return page
    fields={key:user[key] for key in ('player_id','username','name','location','status','joined','last_online','title','url') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    links=[]
    published=user.get('url')
    # A player URL is a self-reference, not a new external ownership claim.
    if isinstance(published,str) and (platform.match(published) or '').casefold()==username.casefold():
        links.append((published,json.dumps({'url':published},ensure_ascii=False),True))
    name=user.get('name') if isinstance(user.get('name'),str) and user['name'].strip() else username
    text=json.dumps({key:user[key] for key in ('name','location','status') if key in user},ensure_ascii=False)
    return Page(url,response,name,text,links=links,
        raw=dict(registry_platform=platform.id,reusable_handle=username,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('player_id','username','joined','last_online','title')}))


async def rubygems_profile(providers,platform,url,handle):
    from .providers import Page,EMAIL_RE
    from urllib.parse import quote
    response=await providers.net.async_get('https://rubygems.org/api/v1/profiles/'+quote(handle,safe='')+'.json',api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','RubyGems profile endpoint did not return an object';return page
    username=user.get('handle')
    if not isinstance(username,str) or username.casefold()!=handle.casefold():
        response.state,response.note='unknown','RubyGems profile handle did not match';return page
    fields={key:user[key] for key in ('id','handle','email') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    emails=[]
    email=user.get('email')
    if isinstance(email,str) and EMAIL_RE.fullmatch(email):emails.append(email)
    # Public contact metadata is retained as an observation, not an unlocked
    # mailbox. The engine's delivered-code gate still controls email lookups.
    return Page(url,response,username,json.dumps({'handle':username}),emails=emails,
        raw=dict(registry_platform=platform.id,reusable_handle=username,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('id','handle')}))


async def bluesky_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,EMAIL_RE
    from urllib.parse import urlencode
    expected=handle if '.' in handle else handle+'.bsky.social'
    response=await providers.net.async_get('https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?'+urlencode({'actor':expected}),api=True)
    page=Page(url,response)
    if response.status==400:
        # Only this exact API error for the requested actor establishes that
        # the profile lookup found no account; other 400s remain ambiguous.
        try: error=json.loads(response.body)
        except (ValueError,TypeError): error=None
        if isinstance(error,dict) and error.get('error')=='InvalidRequest' and error.get('message')=='Profile not found':
            response.state='absent';response.note='Bluesky returned Profile not found for the requested actor'
            page.raw['definitive_absence']=True
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Bluesky profile endpoint did not return an object';return page
    username=user.get('handle')
    if not isinstance(username,str) or username.casefold()!=expected.casefold():
        response.state,response.note='unknown','Bluesky returned a different handle';return page
    description=user.get('description','')
    if not isinstance(description,str):
        response.state,response.note='malformed','Bluesky description is not text';return page
    fields={key:user[key] for key in ('did','handle','displayName','description','website','createdAt') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('displayName') if isinstance(user.get('displayName'),str) and user['displayName'].strip() else username
    links=[(target,target,False) for target in URL_RE.findall(description)]
    website=user.get('website')
    if isinstance(website,str) and website.startswith(('https://','http://')):
        links=[(website,json.dumps({'website':website},ensure_ascii=False),True)]+[link for link in links if link[0]!=website]
    return Page(url,response,name,description,links=links[:100],emails=sorted(set(EMAIL_RE.findall(description)))[:5],
        raw=dict(registry_platform=platform.id,reusable_handle=username,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('did','handle','createdAt')}))


async def gravatar_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,EMAIL_RE
    from urllib.parse import quote
    response=await providers.net.async_get('https://api.gravatar.com/v3/profiles/'+quote(handle,safe=''),api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    user=response.json()
    if response.state!='ok':return page
    if not isinstance(user,dict):
        response.state,response.note='malformed','Gravatar profile endpoint did not return an object';return page
    username=user.get('user_login');published=user.get('profile_url')
    if username is None and isinstance(published,str):username=platform.match(published)
    if not isinstance(username,str) or username.casefold()!=handle.casefold():
        response.state,response.note='unknown','Gravatar profile slug did not match the requested account';return page
    description=user.get('description','')
    if not isinstance(description,str):
        response.state,response.note='malformed','Gravatar description is not text';return page
    fields={key:user[key] for key in ('hash','user_login','profile_url','display_name','description','location') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    links=[]
    if isinstance(published,str) and (platform.match(published) or '').casefold()==handle.casefold():
        links.append((published,json.dumps({'profile_url':published},ensure_ascii=False),True))
    links.extend((target,target,False) for target in URL_RE.findall(description) if target not in {link[0] for link in links})
    accounts=user.get('verified_accounts',[])
    if not isinstance(accounts,list):
        response.state,response.note='malformed','Gravatar linked-account list is not an array';return page
    for account in accounts[:100]:
        if not isinstance(account,dict) or account.get('is_hidden') is not False:continue
        target=account.get('url')
        if not isinstance(target,str):continue
        try:
            parsed=urlsplit(target)
            if parsed.scheme not in ('https','http') or not parsed.hostname or parsed.username or parsed.password:continue
        except ValueError:continue
        if target not in {link[0] for link in links}:
            links.append((target,json.dumps(account,ensure_ascii=False),True))
    name=user.get('display_name') if isinstance(user.get('display_name'),str) and user['display_name'].strip() else username
    return Page(url,response,name,description,links=links[:100],emails=sorted(set(EMAIL_RE.findall(description)))[:5],
        raw=dict(registry_platform=platform.id,reusable_handle=username,account_quote=quotation),
        facts=public_facts(response,{key:user.get(key) for key in ('hash','profile_url')}))


async def mastodon_profile(providers,platform,url,handle):
    from urllib.parse import urlencode
    from datetime import datetime
    from .providers import Page,ProfileHTML
    from .model import canonical,identity
    host = urlsplit(url).hostname
    endpoint = 'https://' + host + '/api/v1/accounts/lookup?' + urlencode({'acct': handle})
    response = await providers.net.async_get(endpoint, api=True)
    data = response.json()
    if response.state != 'ok':
        return Page(url,response)
    valid = isinstance(data, dict) and isinstance(data.get('id'), str) and 0 < len(data['id']) <= 200
    valid = valid and isinstance(data.get('username'), str) and data['username'].casefold() == handle.casefold()
    valid = valid and isinstance(data.get('url'), str)
    try:
        valid = valid and canonical(data.get('url', '')).casefold() == canonical(url).casefold()
    except (ValueError, TypeError):
        valid = False
    if not valid or not isinstance(data.get('fields'), list):
        response.state, response.note = 'unknown', 'Lookup is not the requested local Mastodon-compatible profile'
        return Page(url,response)
    links, records = [], {}
    for field in data['fields'][:40]:
        if not isinstance(field, dict) or not isinstance(field.get('value'), str):
            continue
        parser = ProfileHTML(url)
        parser.feed(field['value'][:20000])
        targets = {}
        for target, quotation, ownership in parser.links:
            try:
                targets[canonical(target)] = ownership
            except (ValueError, TypeError):
                pass
        stamp = field.get('verified_at')
        verified = None
        if stamp is None and 'verified_at' in field:
            verified = False
        elif isinstance(stamp, str) and len(targets) == 1 and len(field['value']) <= 20000:
            try:
                parsed = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
                observed = datetime.fromisoformat(response.fetched_at.replace('Z', '+00:00'))
                verified = True if parsed.tzinfo is not None and observed.tzinfo is not None and parsed <= observed else None
            except (ValueError, TypeError):
                pass
        for target, ownership in list(targets.items())[:20]:
            service, alias = identity(target)
            record = dict(provider='mastodon-compatible', source_account=url, source_account_id=data['id'],
                          source_url=response.url, source_hash=response.body_hash, fetched_at=response.fetched_at,
                          service=service, account_id=target, identifier_kind='profile_url', display_name=alias,
                          field_name=field.get('name', ''), target_url=target, provider_verified=verified,
                          verification_timestamp=stamp, relation='profile_field_link',
                          quote=json.dumps(field, ensure_ascii=False), identity_probability=None,
                          resolution='Published profile field; provider verification recorded separately')
            links.append((target, record['quote'], ownership or verified is True, record))
            if target not in records or verified is True:
                records[target] = record
    parser = ProfileHTML(url)
    if isinstance(data.get('note'), str):
        parser.feed(data['note'][:100000])
    links.extend(parser.links)
    text = ' '.join(parser.words)
    name = data.get('display_name') if isinstance(data.get('display_name'), str) else data['username']
    return Page(url, response, name or data['username'], text, links=links,
                raw=dict(account_id=data['id'],username=data['username'],reusable_handle=data['username'],account_quote=json.dumps({key:data.get(key) for key in ('id','username','url','display_name','note','fields')},ensure_ascii=False)), connections=list(records.values()),
                facts=public_facts(response,{k:data.get(k) for k in ('id','username','display_name','created_at','url')}))


async def crates_profile(providers,platform,url,handle):
    from .providers import Page
    response=await providers.net.async_get(platform.endpoint(handle),api=True)
    page=Page(url,response)
    if response.state!='ok':return page
    payload=response.json()
    user=payload.get('user') if isinstance(payload,dict) else None
    if not isinstance(user,dict):
        response.state='malformed';response.note='Crates user API did not return a user object';return page
    login=user.get('login')
    if not isinstance(login,str) or login.casefold()!=handle.casefold():
        response.state='unknown';response.note='Crates user login did not match the requested account';return page
    fields={key:user[key] for key in ('id','login','name','url','created_at','github_username_matches') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    name=user.get('name')
    if not isinstance(name,str) or not name.strip():name=login
    links=[]
    # crates.io usernames need not remain equal to GitHub usernames. Only use
    # the provider's explicit match flag and published URL, never invent one.
    target=user.get('url')
    if user.get('github_username_matches') is True and isinstance(target,str):
        parsed=urlsplit(target)
        if parsed.scheme=='https' and parsed.hostname=='github.com' and not parsed.username and not parsed.password:
            links.append((target,json.dumps({'url':target,'github_username_matches':True}),True))
    return Page(url,response,name,quotation,links=links,
        raw=dict(reusable_handle=login,account_quote=quotation,registry_platform=platform.id),
        facts=public_facts(response,fields))


async def youtube_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE
    response=await providers.net.async_get(url)
    page=Page(url,response)
    if response.state!='ok':return page
    metadata=None
    for match in re.finditer(r'(?:var\s+)?ytInitialData\s*=\s*',response.body):
        try:
            data,_=json.JSONDecoder().raw_decode(response.body[match.end():])
            record=data.get('metadata',{}).get('channelMetadataRenderer') if isinstance(data,dict) else None
        except (ValueError,AttributeError):continue
        if isinstance(record,dict):metadata=record;break
    if metadata is None:
        # Some public responses expose account-bound canonical/title metadata
        # and rel=me links without an initial-data object. Apply the same strict
        # HTML binding rules used elsewhere; a generic shell still stays unknown.
        return await public_html(providers,platform,url,handle)
    published=[metadata.get('vanityChannelUrl')]
    if isinstance(metadata.get('ownerUrls'),list):published.extend(metadata['ownerUrls'])
    if not any(isinstance(target,str) and (platform.match(target) or '').casefold()==handle.casefold() for target in published):
        response.state='unknown';response.note='YouTube channel metadata does not bind to the requested handle';return page
    channel_id=metadata.get('externalId')
    if not isinstance(channel_id,str) or not re.fullmatch(r'UC[A-Za-z0-9_-]{22}',channel_id):
        response.state='malformed';response.note='YouTube channel metadata lacks a valid channel ID';return page
    name,description=metadata.get('title'),metadata.get('description','')
    if not isinstance(name,str) or not name.strip() or not isinstance(description,str):
        response.state='malformed';response.note='YouTube channel title/description has an invalid shape';return page
    fields={key:metadata.get(key) for key in ('title','description','externalId','vanityChannelUrl','channelUrl')}
    quotation=json.dumps(fields,ensure_ascii=False)
    # Only URLs in the bound channel description, never platform navigation.
    links=[(target,target,False) for target in URL_RE.findall(description)]
    return Page(url,response,name,description,links=links[:100],raw=dict(
        reusable_handle=handle,account_quote=quotation,registry_platform=platform.id),facts=public_facts(response,fields))


async def github_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,keybase_url
    from urllib.parse import quote,urlencode
    handle=handle.casefold()
    r = await providers.net.async_get("https://api.github.com/users/" + quote(handle), api=True)
    d = r.json()
    if not isinstance(d, dict) or not isinstance(d.get("login"), str):
        if r.state == "ok":
            r.state = "malformed"
        return Page(url, r)
    if d.get("type") != "User" or d["login"].lower() != handle.lower():
        r.state, r.note = "malformed", "Endpoint is not the requested human account"
        return Page(url, r)
    text = json.dumps({k: d.get(k) for k in ("name", "bio", "location", "company", "blog", "email", "twitter_username")}, ensure_ascii=False)
    links = []
    blog = d.get("blog")
    if blog:
        links.append((blog if "://" in blog else "https://" + blog, json.dumps({"blog": blog}), True))
    if d.get("twitter_username"):
        links.append(("https://x.com/" + d["twitter_username"], json.dumps({"twitter_username": d["twitter_username"]}), True))
    links += [(u, u, False) for u in URL_RE.findall(d.get("bio") or "")]
    return Page(url, r, d.get("name") or "", text, links,
                [d["email"]] if d.get("email") else [], d,
                facts=public_facts(r,{k:d.get(k) for k in ('id','login','name','created_at','html_url')}))


async def gitlab_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,keybase_url
    from urllib.parse import quote,urlencode
    handle=handle.casefold()
    r = await providers.net.async_get("https://gitlab.com/api/v4/users?" + urlencode({"username": handle}), api=True)
    data = r.json()
    if data == []:
        r.state = "absent"
        return Page(url, r)
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        if r.state == "ok":
            r.state = "malformed"
        return Page(url, r)
    d = data[0]
    if not isinstance(d.get("username"), str) or d["username"].lower() != handle.lower():
        r.state = "malformed"
        return Page(url, r)
    if isinstance(d.get("id"), int):
        r = await providers.net.async_get("https://gitlab.com/api/v4/users/" + str(d["id"]), api=True)
        details = r.json()
        if not isinstance(details, dict) or details.get("username", "") != d["username"]:
            if r.state == "ok":
                r.state, r.note = "malformed", "Public GitLab profile details do not match requested account"
            return Page(url, r)
        d = details
    links = [(d[k], json.dumps({k: d[k]}), True) for k in ("website_url",) if d.get(k)]
    text = json.dumps({k: d.get(k) for k in ("name", "bio", "location", "organization", "website_url", "public_email")})
    return Page(url, r, d.get("name") or "", text, links,
                [d["public_email"]] if d.get("public_email") else [], d,
                facts=public_facts(r,{k:d.get(k) for k in ('id','username','name','created_at','web_url')}))


async def keybase_profile(providers,platform,url,handle):
    from .providers import Page,URL_RE,keybase_url
    from urllib.parse import quote,urlencode
    handle=handle.casefold()
    r = await providers.net.async_get(keybase_url("usernames", handle), api=True)
    data = r.json()
    if not isinstance(data, dict) or data.get("status", {}).get("code") != 0:
        if r.state == "ok":
            r.state = "unknown"
        return Page(url, r)
    users = data.get("them", [])
    if not users or users == [None]:
        r.state = "absent"
        return Page(url, r)
    d = users[0]
    if not isinstance(d, dict) or d.get("basics", {}).get("username", "").lower() != handle.lower():
        r.state = "malformed"
        return Page(url, r)
    profile = d.get("profile") or {}
    if not isinstance(profile, dict) or not isinstance(profile.get("bio") or "", str):
        r.state, r.note = "malformed", "Keybase profile fields have an invalid shape"
        return Page(url, r)
    text = json.dumps(profile)
    links = [(u, u, False) for u in URL_RE.findall(profile.get("bio") or "")]
    return Page(url, r, profile.get("full_name") or d['basics']['username'], text, links, [], d)


async def steam_profile(providers,platform,url,handle):
    from .providers import Page,ProfileHTML,URL_RE
    from .model import canonical
    import xml.etree.ElementTree as ET
    response = await providers.net.async_get(canonical(url) + '?xml=1')
    if response.state != 'ok':
        return Page(url, response)
    if '<!DOCTYPE' in response.body.upper() or '<!ENTITY' in response.body.upper():
        response.state, response.note = 'unknown', 'DTD/entity declarations refused'
        return Page(url, response)
    try:
        root = ET.fromstring(response.body)
    except (ET.ParseError, ValueError):
        response.state, response.note = 'unknown', 'Public Steam response is not profile XML'
        return Page(url, response)
    if root.tag != 'profile':
        if (root.findtext('error') or '').strip() == 'The specified profile could not be found.':
            response.state, response.note = 'absent', 'Steam explicitly reports that the requested profile was not found'
            return Page(url, response)
        response.state, response.note = 'unknown', 'Public Steam response lacks a profile'
        return Page(url, response)
    account_id = root.findtext('steamID64') or ''
    vanity = root.findtext('customURL') or ''
    privacy = root.findtext('privacyState') or ''
    by_id = urlsplit(url).path.startswith('/profiles/')
    if not re.fullmatch(r'[0-9]{17}', account_id) or (by_id and account_id != handle) or (
        not by_id and vanity.casefold() != handle.casefold()):
        response.state, response.note = 'unknown', ('Restricted Steam response does not expose the requested vanity binding'
            if privacy != 'public' and not vanity and not by_id else 'Public Steam XML does not match the requested account')
        return Page(url, response)
    name = root.findtext('steamID') or ''
    facts = public_facts(response, {'steamID64':account_id, 'steamID':name, 'customURL':vanity, 'privacyState':privacy})
    if privacy != 'public':
        response.state, response.note = 'unknown', 'Steam account exists but its public profile data is restricted'
        return Page(url, response, name, facts=facts)
    facts += public_facts(response, {'memberSince':root.findtext('memberSince')})
    summary = root.findtext('summary') or ''
    parser = ProfileHTML(url)
    parser.feed(summary[:100000])
    links = list(parser.links)
    linked = {u for u,_,_ in links}
    links += [(u, json.dumps({'summary':summary},ensure_ascii=False), False)
              for u in URL_RE.findall(summary)[:30] if u not in linked]
    return Page(url, response, name, ' '.join(parser.words), links=links,
                raw={'account_id':account_id}, facts=facts)


async def discord_profile(providers,platform,url,handle):
    from .providers import Page
    from .connections import discord_connections
    from .xbox import resolve_xbox
    account_id=handle
    suffix = '#account=' + account_id
    me = await providers.net.async_get('https://discord.com/api/v10/users/@me' + suffix, api=True)
    if me.state != 'ok':
        return Page(url,me)
    user = me.json()
    if not isinstance(user, dict) or user.get('id') != account_id or user.get('bot') is True:
        if me.state == 'ok':
            me.state, me.note = 'unknown', 'OAuth account does not match the supplied Discord seed'
        return Page(url, me)
    response = await providers.net.async_get('https://discord.com/api/v10/users/@me/connections' + suffix, api=True)
    items = response.json()
    if response.state != 'ok':
        return Page(url, response)
    try:
        records = discord_connections(items, response.url, url, response)
    except ValueError as exc:
        response.state, response.note = 'malformed', str(exc)
        return Page(url, response)
    records = [await resolve_xbox(providers.net, record) if record['service'] == 'xbox' else record for record in records]
    # Only claims with a reliable destination become traversable links.
    links = [(r['target_url'], r['quote'], r['provider_verified'] is True, r)
             for r in records if r['target_url']]
    return Page(url, response, user.get('username', ''), links=links, connections=records,
                facts=public_facts(me,{k:user.get(k) for k in ('id','username','global_name')}))


async def x_profile(providers,platform,url,handle):
    from .providers import Page
    from .net import Response
    from .model import now
    token=os.getenv('X_BEARER_TOKEN','')
    endpoint=platform.endpoint(handle)
    if providers.net.mode=='live' and not re.fullmatch(r'[A-Za-z0-9%._~+/=-]{10,4096}',token):
        providers.net.authorize()
        response=providers.net.log(Response(endpoint,0,'',{},now(),'blocked','BLOCKED-AUTH: X_BEARER_TOKEN missing or invalid; no request sent'))
        return Page(url,response,raw={'access_status':'BLOCKED-AUTH','account_quote':'Local configuration refusal: no X bearer token; no provider response exists.'})
    response=await providers.net.async_get(endpoint,api=True)
    page=Page(url,response)
    if response.state!='ok':
        if response.status==401:response.note='BLOCKED-AUTH: X rejected the bearer token'
        return page
    payload=response.json()
    user=payload.get('data') if isinstance(payload,dict) else None
    if not isinstance(user,dict) or not isinstance(user.get('username'),str) or user['username'].casefold()!=handle.casefold():
        response.state='unknown';response.note='X user response did not bind the requested username';return page
    if not isinstance(user.get('id'),str) or not re.fullmatch(r'[0-9]{1,30}',user['id']):
        response.state='malformed';response.note='X user response has no valid account ID';return page
    description=user.get('description','')
    if not isinstance(description,str):
        response.state='malformed';response.note='X description has an invalid shape';return page
    fields={key:user[key] for key in ('id','username','name','description','url','created_at','protected','verified') if key in user}
    quotation=json.dumps(fields,ensure_ascii=False)
    links=[]
    entities=user.get('entities',{})
    entries=entities.get('url',{}).get('urls',[]) if isinstance(entities,dict) and isinstance(entities.get('url',{}),dict) else []
    for entry in entries if isinstance(entries,list) else []:
        target=entry.get('expanded_url') if isinstance(entry,dict) else None
        if isinstance(target,str) and target.startswith(('https://','http://')):links.append((target,json.dumps(entry,ensure_ascii=False),True))
    name=user.get('name') if isinstance(user.get('name'),str) else user['username']
    return Page(url,response,name or user['username'],description,links=links,raw=dict(
        reusable_handle=user['username'],account_quote=quotation,registry_platform=platform.id),facts=public_facts(response,fields))
