from __future__ import annotations
from dataclasses import dataclass, field
from html.parser import HTMLParser
import html
import json
import os
import re
import asyncio
import base64
import hashlib
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit, parse_qs
from .model import canonical, identity
from .net import search_url, groq_search_payload, run_sync
from .connections import discord_connections
from .structured import profile_claims
from .xbox import resolve_xbox
from .configuration import SEARCH_PROVIDERS, default_search_provider
from .search_relevance import relevance_floor, search_score

URL_RE = re.compile(r"https?://[^\s<>\"'\[\]()]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}")
MAILTO_RE = re.compile(r'''mailto:[^\s<>"')\]]+''', re.I)


def published_emails(text, links=()):
    """Collect literal text and mailto recipients, without guessing addresses."""
    addresses = set(EMAIL_RE.findall(MAILTO_RE.sub(' ', text)))
    targets = [target for target, *_ in links]
    targets.extend(match.group() for match in MAILTO_RE.finditer(text))
    for target in targets:
        if not isinstance(target, str):continue
        try:parsed = urlsplit(target)
        except ValueError:continue
        if parsed.scheme.casefold() != 'mailto':continue
        for recipient in unquote(parsed.path).split(','):
            recipient = recipient.strip()
            if EMAIL_RE.fullmatch(recipient):addresses.add(recipient)
    return sorted(addresses)


def github_readme_text(data):
    if not isinstance(data,dict) or data.get('encoding')!='base64' or not isinstance(data.get('content'),str):
        raise ValueError('README lacks base64 content')
    encoded=''.join(data['content'].split())
    if len(encoded)>140000:raise OverflowError('README exceeds 100 kB read limit')
    raw=base64.b64decode(encoded,validate=True)
    if len(raw)>100000:raise OverflowError('README exceeds 100 kB read limit')
    if 'sha' in data:
        sha=data['sha'];blob=b'blob '+str(len(raw)).encode()+b'\0'+raw
        if not isinstance(sha,str) or len(sha) not in (40,64) or not re.fullmatch(r'[a-fA-F0-9]+',sha):raise ValueError('Invalid README blob hash')
        actual=(hashlib.sha1 if len(sha)==40 else hashlib.sha256)(blob).hexdigest()
        if actual!=sha.lower():raise ValueError('README content does not match its blob hash')
    return raw.decode('utf-8')


def readme_link_records(text):
    records=[]
    label=r'my\s+(?:personal\s+)?(?:linkedin|twitter|x|gitlab|github|medium|wattpad|reddit|blog|website|channel|profile|portfolio)(?:\s+(?:profile|account|channel))?'
    for match in URL_RE.finditer(text):
        # Markdown and HTML image sources render a decoration, not a link to
        # the author. In a linked badge, keep the outer link destination.
        start=text.rfind('\n',0,match.start())+1;end=text.find('\n',match.end())
        line=text[start:end if end>=0 else len(text)]
        prefix=text[start:match.start()]
        if (re.search(r'!\[[^\]\n]*\]\(\s*<?$',prefix) or
            re.search(r'<img\b[^>]*\bsrc\s*=\s*["\']?$',prefix,re.I)):
            continue
        try:
            parsed=urlsplit(html.unescape(match.group()))
            canonical(match.group())
        except (ValueError,TypeError):continue
        if ((parsed.hostname or '').casefold() in ('img.shields.io','shields.io') or
            re.search(r'\.(?:png|jpe?g|gif|svg|webp|ico|avif)(?:$|/)',parsed.path,re.I)):
            continue
        self_label=bool(re.search(r'\['+label+r'\]\($',prefix,re.I) or re.fullmatch(r'\s*(?:[-*]\s*)?'+label+r'\s*:\s*',prefix,re.I))
        heading=text[:start].rstrip().rsplit('\n',1)[-1].strip().lstrip('#').strip()
        heading_claim=bool(not prefix.strip() and re.fullmatch(label+r'\s*:\s*',heading,re.I))
        quotation=(heading+'\n'+line) if heading_claim else line
        records.append((match.group(),quotation[:2000],self_label or heading_claim))
    return records[:100]


@dataclass
class Page:
    url: str
    response: object
    name: str = ""
    text: str = ""
    links: list = field(default_factory=list)
    emails: list = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    connections: list = field(default_factory=list)
    facts: list = field(default_factory=list)


class ProfileHTML(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.links, self.words, self.names = base, [], [], []
        self.skip, self.title, self.anchor = 0, False, None
        self.script_type, self.script = "", []
        self.navigation_depth = 0
        self.profile_fields = {}
        self.description = ''

    def handle_starttag(self, tag, attrs):
        a = {key: value if isinstance(value, str) else "" for key, value in attrs}
        if tag == 'meta' and (a.get('name', '').lower() == 'description' or
                              a.get('property', '').lower() == 'og:description'):
            self.description = a.get('content', '')
        if tag in ('footer', 'nav'):
            self.navigation_depth += 1
        if tag in ("script", "style", "noscript"):
            self.skip += 1
            if tag == "script":
                self.script_type, self.script = a.get("type", "").lower().split(';')[0].strip(), []
        if tag == "title":
            self.title = True
        directory_navigation = self.navigation_depth and urlsplit(self.base).path.strip('/') and identity(self.base)[0] == 'web'
        if tag == "a" and a.get("href") and not directory_navigation and not self.skip:
            self.anchor = [urljoin(self.base, a["href"]), a.get("rel", ""), [], self.get_starttag_text()]
        if tag == 'link' and 'me' in a.get('rel', '').lower().split() and a.get('href'):
            # Hosted profile subpages often inherit the site's own verification
            # tag. It does not assert ownership by the person shown on this page.
            self.links.append((urljoin(self.base, a['href']), self.get_starttag_text(),
                               not urlsplit(self.base).path.strip('/')))
        if tag == "meta":
            key = a.get("property", a.get("name", ""))
            if key in ("og:title", "twitter:title"):
                self.names.append(a.get("content", ""))
            if key in ("description", "og:description"):
                self.words.append(a.get("content", ""))

    def handle_endtag(self, tag):
        if tag in ('footer', 'nav'):
            self.navigation_depth = max(0, self.navigation_depth - 1)
        if tag == "a" and self.anchor:
            url, rel, words, raw = self.anchor
            text = " ".join(words)
            parsed = urlsplit(url)
            # Preserve the published destination of known public link wrappers.
            # The normal transport still validates every destination and redirect.
            if ((parsed.hostname in ("youtube.com", "www.youtube.com") and parsed.path == "/redirect") or
                (parsed.hostname in ('linkedin.com','www.linkedin.com') and parsed.path == '/redir/redirect') or
                parsed.hostname == "outbound.reddit.com"):
                params = parse_qs(parsed.query)
                target = (params.get("q") or params.get("url") or [""])[0]
                if target.startswith(("https://", "http://")):
                    url = target
            generic_subpage = bool(urlsplit(self.base).path.strip('/')) and identity(self.base)[0] == 'web'
            self_label = bool(re.search(r'\bmy\s+(?:github|linkedin|twitter|profile|channel|website|blog)\b', text, re.I))
            self.links.append((url, raw + text + "</a>", self_label or ("me" in rel.split() and not generic_subpage)))
            self.anchor = None
        if tag == "title":
            self.title = False
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
            if tag == "script" and self.script_type == "application/ld+json":
                try:
                    value = json.loads("".join(self.script))
                    from .structured import profile_fields
                    self.profile_fields.update(profile_fields(value, self.base))
                    names, text, links = profile_claims(value, self.base)
                    self.names.extend(names)
                    self.words.extend(text)
                    self.links.extend(links)
                except (ValueError, TypeError, AttributeError, RecursionError):
                    pass

    def handle_data(self, data):
        if self.skip:
            if self.script_type == "application/ld+json":
                self.script.append(data)
            return
        if data.strip():
            self.words.append(data.strip())
            if self.title:
                self.names.append(data.strip())
            if self.anchor:
                self.anchor[2].append(data.strip())


class Providers:
    def __init__(self, transport, search_provider=None, *, min_relevance=None):
        self.net = transport
        self.min_relevance = relevance_floor(min_relevance)
        config = transport.cache / "search-provider.json"
        if search_provider is None and transport.mode == "offline" and config.exists():
            search_provider = json.loads(config.read_text())["provider"]
        self.search_provider = search_provider or default_search_provider()
        if self.search_provider not in SEARCH_PROVIDERS:
            raise ValueError("Search provider must be brave, groq or tavily")
        if transport.mode == "live":
            config.write_text(json.dumps({"provider": self.search_provider}), encoding="utf-8")

    def search(self, query):
        return run_sync(self.async_search(query))

    def profile(self, url):
        return run_sync(self.async_profile(url))

    def commits(self, handle):
        return run_sync(self.async_commits(handle))

    async def async_domain_registration(self, profile_url):
        """Look up the registrable domain; the result does not establish profile ownership."""
        from .model import registrable_domain
        from .platform_registry import platforms
        from .registry_adapters import rdap_domain
        host = registrable_domain(profile_url)
        platform = next(p for p in platforms() if p.id == 'whois')
        return await rdap_domain(self, platform, platform.endpoint(host), host)

    async def async_discover(self, name, *, on_result=None):
        """Public platform-wide name searches, independent of any account roster."""
        endpoints = [
            ("github", "https://api.github.com/search/users?" + urlencode({"q": '"' + name.replace('"', ' ') + '" in:fullname', "per_page": 10})),
            ("gitlab", "https://gitlab.com/api/v4/users?" + urlencode({"search": name, "per_page": 10})),
        ]
        responses = await asyncio.gather(*(self.net.async_get(url, api=True) for _, url in endpoints))
        found = []
        for (platform, _), response in zip(endpoints, responses):
            platform_hits = []
            data = response.json()
            if response.state != "ok":
                if on_result:
                    on_result(platform, response, platform_hits)
                continue
            entries = data.get("items") if platform == "github" and isinstance(data, dict) else data
            if not isinstance(entries, list):
                response.state, response.note = "malformed", "Public user search did not return a user list"
                if on_result:
                    on_result(platform, response, platform_hits)
                continue
            if platform == "github" and data.get("incomplete_results"):
                response.note = "Public user search reports incomplete results"
            for item in entries[:10]:
                if not isinstance(item, dict):
                    continue
                url = item.get("html_url") if platform == "github" else item.get("web_url")
                if isinstance(url, str) and (platform != "github" or item.get("type") == "User"):
                    platform_hits.append((url, response, json.dumps({k: item[k] for k in ("login", "username", "name", "html_url", "web_url") if k in item}, ensure_ascii=False)))
            found.extend(platform_hits)
            if on_result:
                on_result(platform, response, platform_hits)
        return found

    async def async_profile_content(self, handle):
        """Fetch GitHub's public social fields and the owner's profile README."""
        social_url = "https://api.github.com/users/" + quote(handle) + "/social_accounts"
        readme_url = "https://api.github.com/repos/" + quote(handle) + "/" + quote(handle) + "/readme"
        social, readme = await asyncio.gather(self.net.async_get(social_url, api=True),
                                            self.net.async_get(readme_url, api=True))
        pages = []
        data = social.json()
        if isinstance(data, list):
            links = [(item["url"], json.dumps(item, ensure_ascii=False), True)
                     for item in data if isinstance(item, dict) and isinstance(item.get("url"), str)]
            pages.append(Page("https://github.com/" + handle, social, links=links[:20]))
        elif social.state == "ok":
            self.protocol_failure(social,'malformed','GitHub social accounts did not return a list')
        data = readme.json()
        if isinstance(data, dict) and data.get("encoding") == "base64" and isinstance(data.get("content"), str):
            try:
                text = github_readme_text(data)
            except OverflowError:
                self.protocol_failure(readme,'unknown','Profile README exceeds 100 kB read limit; not parsed')
            except (ValueError, UnicodeError):
                self.protocol_failure(readme,'malformed','Profile README base64, UTF-8 or blob hash is invalid')
            else:
                links=readme_link_records(text)
                pages.append(Page("https://github.com/" + handle, readme, text=text, links=links[:100],
                                  emails=published_emails(text)))
        elif readme.state == "ok":
            self.protocol_failure(readme,'malformed','Profile README lacks base64 content')
        from .self_declaration import annotate_profile
        return [annotate_profile(page) for page in pages]

    def protocol_failure(self,response,state,note):
        response.state,response.note=state,note
        if self.net.mode=='live' and response.status>0:
            self.net.authorize();self.net.put(response)

    async def async_repository_content(self,handle,*,deep=False,on_page=None):
        """Read owned public repositories; deep mode paginates and reads every README."""
        from .email_public import public_url
        account_url='https://github.com/'+handle
        base='https://api.github.com/users/'+quote(handle,safe='')+'/repos?type=owner&sort=updated&direction=desc&per_page='+('100' if deep else '30')
        pages=[];selected=[];seen=set();number=1
        def record(page):
            pages.append(page)
            if on_page:on_page(page)
        while True:
            endpoint=base+('&page='+str(number) if deep else '')
            response=await self.net.async_get(endpoint,api=True)
            raw=dict(content_kind='repository_inventory',document_url=endpoint,context_is_biographical=False)
            if response.state!='ok':
                if deep:record(Page(account_url,response,raw=raw))
                return pages
            data=response.json()
            if not isinstance(data,list):
                self.protocol_failure(response,'malformed','GitHub repository listing is not an array')
                if deep:record(Page(account_url,response,raw=raw))
                return pages
            metadata=[];omitted=0;links=[]
            for repo in data[:100 if deep else 30]:
                owner=repo.get('owner') if isinstance(repo,dict) else None
                name=repo.get('name') if isinstance(repo,dict) else None
                if (not isinstance(owner,dict) or owner.get('type')!='User' or not isinstance(owner.get('login'),str)
                    or owner['login'].casefold()!=handle.casefold() or not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',name)
                    or name in ('.','..') or not isinstance(repo.get('full_name'),str)
                    or repo.get('full_name','').casefold()!=(handle+'/'+name).casefold()
                    or not public_url(repo.get('html_url'),host='github.com')
                    or urlsplit(repo['html_url']).path.strip('/').casefold()!=(handle+'/'+name).casefold()):
                    omitted+=1;continue
                if repo.get('private') is not False or repo.get('fork') is not False or (not deep and repo.get('archived') is not False):continue
                fields={key:repo[key] for key in ('name','full_name','html_url','homepage','description','updated_at','fork','private','archived') if key in repo}
                metadata.append(fields)
                if deep:
                    for target in [repo.get('homepage'),*URL_RE.findall(repo.get('description') or '')]:
                        if public_url(target):links.append((target,json.dumps(fields,ensure_ascii=False),False))
                if name.casefold()!=handle.casefold() and name.casefold() not in seen:
                    selected.append((name,fields));seen.add(name.casefold())
            note=dict(repositories=metadata,listing_limit=100 if deep else 30,readme_limit=None if deep else 3,
                unbound_records_omitted=omitted,inventory_page=number,
                coverage='Paginated public original repositories including archived repositories' if deep else 'Bounded recent public original repositories; not a complete repository history')
            record(Page(account_url,response,text=json.dumps(note,ensure_ascii=False),links=links,raw=dict(raw,
                published_links=[dict(url=url,quote=quotation,ownership_claim=claimed) for url,quotation,claimed in links],
                repositories=metadata,inventory_complete=len(data)<100 if deep else False)))
            if not deep or len(data)<100:break
            number+=1
        for name,fields in selected if deep else selected[:3]:
            readme=await self.net.async_get('https://api.github.com/repos/'+quote(handle,safe='')+'/'+quote(name,safe='')+'/readme',api=True)
            raw=dict(content_kind='repository_readme',document_url=readme.url,repository=fields['full_name'],context_is_biographical=False)
            if readme.state!='ok':
                if deep:record(Page(account_url,readme,raw=raw))
                continue
            document=readme.json()
            if not isinstance(document,dict) or document.get('type')!='file' or not public_url(document.get('html_url'),host='github.com'):
                self.protocol_failure(readme,'unknown','Repository README lacks a bound public file URL')
                if deep:record(Page(account_url,readme,raw=raw))
                continue
            parts=urlsplit(document['html_url']).path.strip('/').split('/')
            if len(parts)<5 or parts[0].casefold()!=handle.casefold() or parts[1].casefold()!=name.casefold() or parts[2]!='blob':
                self.protocol_failure(readme,'unknown','Repository README points outside the requested owner/repository')
                if deep:record(Page(account_url,readme,raw=raw))
                continue
            try:text=github_readme_text(document)
            except (OverflowError,ValueError,UnicodeError) as error:
                self.protocol_failure(readme,'unknown' if isinstance(error,OverflowError) else 'malformed','Repository README exceeds read limit or has invalid base64, UTF-8 or blob hash')
                if deep:record(Page(account_url,readme,raw=raw))
                continue
            records=readme_link_records(text)
            record(Page(account_url,readme,text=text,links=records if deep else [entry for entry in records if entry[2]],raw=dict(raw,
                document_url=document['html_url'],published_links=[dict(url=url,quote=quotation,ownership_claim=claimed) for url,quotation,claimed in records])))
        return pages

    async def async_search(self, query):
        if self.search_provider == "groq":
            r = await self.net.async_post_json("https://api.groq.com/openai/v1/chat/completions", groq_search_payload(query))
            return r, groq_results(r)
        if self.search_provider == "tavily":
            payload = {
                "query": query, "search_depth": "basic", "auto_parameters": False,
                "max_results": 10, "include_answer": False, "include_raw_content": False,
                "exact_match": bool(re.search(r'"[^\"]+"', query)),
            }
            domains = list(dict.fromkeys(re.findall(r'\bsite:([A-Za-z0-9.-]+)', query)))
            if domains:
                payload.update(include_domains=domains, include_domains_mode='restrict')
            r = await self.net.async_post_json("https://api.tavily.com/search", payload)
            if r.status in (432, 433):
                r.state, r.note = "rate_limited", "Tavily usage limit reached; no paid top-up attempted"
            if r.state != "ok":
                return r, []
            data = r.json()
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                r.state, r.note = "malformed", "Tavily response lacks a result list"
                return r, []
            results = []
            for item in data["results"][:10]:
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    continue
                try:
                    url = canonical(item["url"])
                except (ValueError, TypeError):
                    continue
                score = search_score(item.get('score'))
                results.append({"url": url, "published_url": item['url'], "score": score,
                                "relevance_state": 'candidate' if score is not None and score >= self.min_relevance else 'low_relevance',
                                "title": item.get("title") if isinstance(item.get("title"), str) else url,
                                "description": item.get("content") if isinstance(item.get("content"), str) else ""})
            return r, results
        r = await self.net.async_get(search_url(query), api=True)
        data = r.json()
        if not isinstance(data, dict):
            return r, []
        web = data.get("web", {})
        results = web.get("results", []) if isinstance(web, dict) else None
        if not isinstance(results, list):
            r.state, r.note = "malformed", "Search response lacks a result list"
            return r, []
        return r, [{"url": x["url"], "title": x.get("title") if isinstance(x.get("title"), str) else x["url"],
                    "description": x.get("description") if isinstance(x.get("description"), str) else ""}
                   for x in results[:10] if isinstance(x, dict) and isinstance(x.get("url"), str)]

    async def async_read_public_page(self, url):
        from .public_reader import reader_payload, page_records
        if self.search_provider != 'groq':
            return None, []
        response = await self.net.async_post_json('https://api.groq.com/openai/v1/chat/completions', reader_payload(url))
        records = page_records(response, url)
        if response.state == 'ok' and not records:
            response.state, response.note = 'unknown', 'No URL-bound executed page record; generated answer discarded'
        return response, records

    async def async_profile(self, url):
        from .platform_registry import identify_profile,fetch
        from .self_declaration import annotate_profile
        matched=identify_profile(url) or identify_profile(canonical(url))
        if matched:
            platform,handle=matched
            page=await fetch(self,platform,url,handle)
        else:
            platform,handle=identity(url)
            page=await self.async_federated_profile(url,handle) if platform=="federated" else None
            if page is None:page=await self._async_html_profile(url)
        return annotate_profile(page)

    async def _async_html_profile(self, url):
        r = await self.net.async_get(url)
        page = Page(url, r)
        if r.state != "ok":
            return page
        if "text/html" not in r.headers.get("content-type", ""):
            r.state, r.note = "unknown", "Profile is not HTML"
            return page
        parser = ProfileHTML(r.resolved_url or url)
        try:
            parser.feed(r.body)
        except (ValueError, AssertionError):
            r.state = "malformed"
            return page
        page.name = " ".join(parser.names)[:1000]
        page.text = " ".join(parser.words)[:100000]
        page.links = parser.links[:150]
        page.emails = published_emails(page.text, parser.links)
        page.raw['email_quotes'] = {}
        for target, quotation, *_ in parser.links:
            for address in published_emails('', [(target,)]):
                start_tag = quotation.partition('>')[0] + '>'
                if start_tag in r.body:page.raw['email_quotes'].setdefault(address, start_tag)
        return page

    async def async_steam_profile(self, url, handle):
        from .registry_adapters import steam_profile
        return await steam_profile(self,None,url,handle)

    async def async_federated_profile(self, url, handle):
        from .registry_adapters import mastodon_profile
        page=await mastodon_profile(self,None,url,handle)
        if self.net.mode=='live' and page.response.status>0 and page.response.state!='ok':
            self.net.authorize()
            self.net.put(page.response)
        if page.response.status in (404,410):
            return None  # Unknown server may expose HTML without this API route.
        return page

    async def async_discord_profile(self, url, account_id):
        from .registry_adapters import discord_profile
        return await discord_profile(self,None,url,account_id)

    async def async_commits(self, handle):
        """Read a bounded search window of attributed public GitHub commits.

        Git author metadata is unsigned and does not prove mailbox ownership.
        Each returned address keeps the response that actually contained it.
        """
        found, seen = [], set()
        page_size, page_limit = 100, 5
        finished = set()
        for page_number in range(1, page_limit + 1):
            for role in ('author', 'committer'):
                if role in finished:continue
                if self.net.exhaustion_reason():return found
                query = {"q": role + ":" + handle, "per_page": page_size, "page": page_number}
                r = await self.net.async_get("https://api.github.com/search/commits?" + urlencode(query), api=True)
                if r.state != 'ok':
                    finished.add(role)
                    continue  # Keep earlier observations and the unresolved response.
                data = r.json()
                if not isinstance(data, dict) or not isinstance(data.get("items"), list):
                    self.protocol_failure(r, 'malformed', 'GitHub commit search did not return an item list')
                    finished.add(role)
                    continue
                items = data['items']
                if data.get('incomplete_results') is True:
                    r.note = 'Commit search reports incomplete results; this is not a complete history'
                for item in items[:page_size]:
                    if not isinstance(item, dict):continue
                    account = item.get(role)
                    if (not isinstance(account, dict) or not isinstance(account.get('login'), str)
                            or account['login'].casefold() != handle.casefold()):continue
                    commit = item.get('commit')
                    metadata = commit.get(role) if isinstance(commit, dict) else None
                    email = metadata.get('email') if isinstance(metadata, dict) else None
                    if not isinstance(email, str) or not EMAIL_RE.fullmatch(email):continue
                    normalized = email.casefold()
                    if normalized.endswith('@users.noreply.github.com') or normalized in seen:continue
                    seen.add(normalized)
                    found.append((normalized, r, json.dumps(metadata, ensure_ascii=False)))
                total = data.get('total_count')
                valid_total = type(total) is int and total >= 0
                if len(items) < page_size or (valid_total and page_number * page_size >= total):
                    if valid_total and total > (page_number - 1) * page_size + len(items):
                        r.note = 'Commit search returned fewer rows than its total; this is not a complete history'
                    finished.add(role)
                if page_number == page_limit:
                    r.note = 'Commit search reached the 500-result scan limit for ' + role + '; further commits were not inspected'
            if len(finished) == 2:break
        return found


def keybase_url(field, value):
    return "https://keybase.io/_/api/1.0/user/lookup.json?" + urlencode({field: value, "fields": "basics,profile,public_keys,proofs_summary"})


def groq_results(response):
    data = response.json()
    if not isinstance(data, dict):
        return []
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        response.state, response.note = "malformed", "Groq response lacks choices"
        return []
    message = choices[0].get("message")
    tools = message.get("executed_tools", []) if isinstance(message, dict) else None
    if not isinstance(tools, list):
        response.state, response.note = "malformed", "Groq executed_tools is not a list"
        return []
    # Never parse final answer text, reasoning, or model-generated links. Only
    # structured records from an executed browser search are discovery inputs.
    results, seen, executed, malformed = [], set(), False, False
    scope_issues = []
    response.search_metadata = []
    expected_query = ""
    try:
        expected_query = json.loads(response.request_body)["messages"][-1]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        if tool.get("type") != "browser_search" or tool.get("name") not in (None, "browser.search"):
            continue
        executed = True
        arguments = {}
        try:
            arguments = json.loads(tool.get("arguments", "{}"))
            if not isinstance(arguments, dict):
                arguments = {}
                scope_issues.append('search arguments were not an object')
            if arguments.get("query"):
                response.note = "Groq browser search executed query: " + str(arguments["query"])
                if expected_query and arguments["query"] != expected_query:
                    response.note += " (query rewritten by provider; cannot establish exact-string rarity)"
                    scope_issues.append('query rewritten by provider')
        except (ValueError, TypeError):
            scope_issues.append('search arguments could not be verified')
        if arguments.get('source') not in (None, '', 'web'):
            scope_issues.append('provider executed source filter '+repr(arguments['source']))
        if expected_query and not arguments.get('query'):
            scope_issues.append('executed query was not recorded')
        payload = tool.get("search_results") or {}
        items = payload.get("results", []) if isinstance(payload, dict) else None
        if not isinstance(items, list):
            malformed = True
            continue
        response.search_metadata.append(dict(query=arguments.get('query'),source_filter=arguments.get('source'),
            exact_requested_query=arguments.get('query')==expected_query if expected_query else None,
            result_count=len(items),empty_snippets=sum(not x.get('content') for x in items if isinstance(x,dict)),
            coverage='bounded provider results; general-web completeness is not established'))
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("url"), str) or item["url"] in seen:
                continue
            seen.add(item["url"])
            results.append({"url": item["url"], "title": item.get("title") or item["url"],
                            "description": item.get("content") or ""})
    if not executed:
        response.state, response.note = "unknown", "No executed browser-search record; model text was discarded"
    elif malformed:
        response.state = "unknown" if results else "malformed"
        response.note += "; incomplete search: malformed tool records discarded; valid structured results retained"
    if scope_issues and executed:
        response.state = 'unknown'
        response.note += '; incomplete search scope: '+ '; '.join(dict.fromkeys(scope_issues))
    if hasattr(response, '_event'):
        response._event['search_metadata'] = response.search_metadata
    return results[:10]
