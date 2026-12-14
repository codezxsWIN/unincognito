"""Asynchronous public HTTP, bounded retries, integrity-checked offline receipts."""
from __future__ import annotations
import asyncio
from contextlib import closing, nullcontext
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import html
import json
import os
import re
from pathlib import Path
import socket
import sqlite3
import time
from urllib.parse import urlsplit, urljoin, urlencode, quote, unquote
from urllib.robotparser import RobotFileParser
import httpx
from .model import digest, now

AGENT = "unincognito/0.2 (+operator-consented public footprint mapping)"
MAX_BODY = 2_000_000
HIBP_TEST_CASES = ('account-exists', 'multiple-breaches', 'opt-out')
HIBP_TEST_DOMAIN = 'hibp-integration-tests.com'


def run_sync(coroutine):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)
    coroutine.close()
    raise RuntimeError("Use the async API inside an existing event loop")


@dataclass
class Response:
    url: str
    status: int
    body: str
    headers: dict
    fetched_at: str
    state: str
    note: str = ""
    body_hash: str = ""
    request_body: str = ""
    search_metadata: list = field(default_factory=list)
    resolved_url: str = ''
    redirects: list = field(default_factory=list)
    projection_type: str = ''

    def __post_init__(self):
        self.body_hash = self.body_hash or digest(self.body.encode())

    def __setattr__(self, key, value):
        object.__setattr__(self, key, value)
        if key in ("state", "note") and hasattr(self, "_event"):
            self._event[key] = getattr(self, '_event_redactor', lambda item: item)(value)

    def json(self):
        if self.state != "ok":
            return None
        try:
            return json.loads(self.body)
        except (ValueError, TypeError):
            self.state, self.note = "malformed", "Response is not valid JSON"
            return None


def state_for(status, body, headers):
    if status in (404, 410):
        return "absent"
    if status in (401, 403):
        return "blocked"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "unavailable"
    if status != 200 or not body.strip():
        return "unknown"
    if "text/html" in headers.get("content-type", ""):
        title=re.search(r'<title\b[^>]*>(.*?)</title\s*>',body,re.I|re.S)
        title=html.unescape(re.sub(r'<[^>]+>',' ',title[1])).strip().lower() if title else ''
        gate_title=bool(re.fullmatch(r'(?:just a moment[.!…\s]*|attention required.*cloudflare.*|verify (?:that )?you are human[.!\s]*|access denied[.!\s]*|captcha challenge[.!\s]*|client challenge[.!\s]*|sign in to continue.*)',title))
        visible=re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>',' ',body,flags=re.I|re.S)
        visible=' '.join(html.unescape(re.sub(r'<[^>]+>',' ',visible)).lower().split())
        prompt=bool(re.search(r'\b(?:verify (?:that )?you are human|complete the captcha|complete the security check|sign in to continue)\b',visible))
        form=bool(re.search(r'(?:id=["\']challenge-form["\']|name=["\']cf-turnstile-response["\']|action=["\'][^"\']*captcha)',body,re.I))
        if gate_title or (prompt and form and len(visible)<3000):
            return 'blocked' if title.startswith('access denied') else 'challenge'
    return "ok"


def check_public(url):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Only public HTTP(S) endpoints are allowed")
    if p.port not in (None, 80, 443):
        raise ValueError("Non-web ports are excluded")
    addresses = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("Local, private, reserved and metadata addresses are excluded")


class Transport:
    def __init__(self, cache, mode="live", budget=100, authorize=lambda: None, ttl=86400, *, request_timeout=12,max_attempts=3,follow_redirects=True,time_limit=240,credentials=None,before_request=None,write_guard=nullcontext):
        from .credentials import SecretValues
        self._credentials=SecretValues(credentials) if credentials is not None else None
        self.before_request=before_request
        self.write_guard=write_guard
        self._stop_reason=''
        if mode not in ("live", "offline"):
            raise ValueError("Mode must be live or offline")
        if not isinstance(request_timeout,(int,float)) or not 0<request_timeout<=40:raise ValueError('Invalid HTTP timeout')
        if type(max_attempts) is not int or not 1<=max_attempts<=3:raise ValueError('Invalid HTTP attempt limit')
        if type(follow_redirects) is not bool:raise ValueError('Invalid redirect policy')
        if type(time_limit) not in (int,float) or not 1<=time_limit<=3600:raise ValueError("Invalid scan deadline")
        self.time_limit=time_limit
        self.request_timeout,self.max_attempts,self.follow_redirects=request_timeout,max_attempts,follow_redirects
        self.cache = Path(cache)
        with self.write_guard():self.cache.mkdir(parents=True, exist_ok=True)
        self.mode, self.budget, self.authorize, self.ttl = mode, budget, authorize, ttl
        self.used, self.events, self.last, self.robots = 0, [], {}, {}
        self.policy_decisions = {}
        self.http_attempts=[]
        self.request_context=ContextVar('unincognito_request_context',default={})
        self.cooldowns = {}
        self.minimum_intervals = {}
        self.started = time.monotonic()
        self.client = None
        self.record_redactor = lambda value: value
        self.record_restore = lambda value: value
        self.output_redactor = lambda value: value
        self._loop, self._locks, self._robot_locks = None, {}, {}

    def credential(self,name):
        # An explicit empty mapping deliberately disables all process-global keys.
        return self._credentials.get(name,'') if self._credentials is not None else os.getenv(name,'')

    def redact_credentials(self,value):
        from .credentials import NAMES
        secrets=sorted({self.credential(name) for name in NAMES}-{''},key=len,reverse=True)
        def clean(item):
            if isinstance(item,str):
                decoded=item
                for _ in range(3):
                    next_value=unquote(decoded)
                    if next_value==decoded:break
                    decoded=next_value
                if any(secret in decoded for secret in secrets):item=decoded
                for secret in secrets:
                    item=item.replace(secret,'[redacted-api-key]').replace(secret.replace('/','\\/'),'[redacted-api-key]')
                return item
            if isinstance(item,dict):return {clean(k):clean(v) for k,v in item.items()}
            if isinstance(item,(list,tuple)):return [clean(v) for v in item]
            return item
        return clean(value)

    def redact_body(self,response):
        body=self.redact_credentials(response.body)
        if 'json' in response.headers.get('content-type','').lower():
            try:
                parsed=json.loads(body);cleaned=self.redact_credentials(parsed)
                if parsed!=cleaned:body=json.dumps(cleaned,ensure_ascii=False)
            except (ValueError,TypeError):pass
        return body

    def exhaustion_reason(self):
        if self._stop_reason:return self._stop_reason
        if self.used>=self.budget:return 'Request budget exhausted'
        if time.monotonic()-self.started>=self.time_limit:return 'Scan deadline exhausted'
        return ''

    def _lock(self, key, robots=False):
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._loop, self._locks, self._robot_locks = loop, {}, {}
        locks = self._robot_locks if robots else self._locks
        return locks.setdefault(key, asyncio.Lock())

    def cooldown_remaining(self, host):
        """Share provider Retry-After across runs/processes using the receipt cache."""
        path = self.cache / 'provider-cooldowns.sqlite3'
        deadline = 0
        if path.exists():
            with closing(sqlite3.connect(path, timeout=5)) as db:
                row = db.execute('SELECT until_epoch FROM cooldowns WHERE host=?', (host,)).fetchone()
                deadline = row[0] if row else 0
        return max(self.cooldowns.get(host, 0) - time.monotonic(), deadline - time.time(), 0)

    def remember_cooldown(self, host, seconds):
        with self.write_guard():self._remember_cooldown(host,seconds)

    def _remember_cooldown(self, host, seconds):
        self.cooldowns[host] = time.monotonic() + seconds
        with closing(sqlite3.connect(self.cache / 'provider-cooldowns.sqlite3', timeout=5)) as db:
            db.execute('CREATE TABLE IF NOT EXISTS cooldowns (host TEXT PRIMARY KEY, until_epoch REAL NOT NULL)')
            db.execute('INSERT INTO cooldowns VALUES (?,?) ON CONFLICT(host) DO UPDATE SET '
                       'until_epoch=MAX(until_epoch,excluded.until_epoch)', (host, time.time() + seconds))
            db.commit()

    async def __aenter__(self):
        if self.mode == "live":
            from .public_network import public_transport
            self.client = httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                           transport=public_transport())
        return self

    async def __aexit__(self, *args):
        if self.client:
            await self.client.aclose()
            self.client = None

    def put(self, response):
        # Hold the tenant's deletion lock through the actual filesystem write.
        # Checking authorization before this block would leave a TOCTOU race.
        with self.write_guard():self._put(response)

    def _put(self, response):
        body=self.redact_body(response)
        if body!=response.body:
            response.body=body
            response.note+='; credential values removed before persistence'
        body = response.body.encode()
        response.body_hash = digest(body)
        blobs = self.cache / "bodies"
        blobs.mkdir(exist_ok=True)
        (blobs / response.body_hash).write_bytes(body)
        metadata = asdict(response)
        metadata.pop("body")
        metadata = self.redact_credentials(self.record_redactor(metadata))
        path = self.cache / (digest(response.url.encode()) + ".json")
        path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    def cached(self, url):
        if url in self.policy_decisions:return self.policy_decisions[url]
        path = self.cache / (digest(url.encode()) + ".json")
        if not path.exists():
            return None
        try:
            metadata = self.record_restore(json.loads(path.read_text(encoding="utf-8")))
            body = (self.cache / "bodies" / metadata["body_hash"]).read_bytes()
            if digest(body) != metadata["body_hash"]:
                raise ValueError("Receipt body hash mismatch")
            response=Response(body=body.decode(), **metadata)
            sanitized=self.redact_body(response)
            if sanitized!=response.body:
                response.body=sanitized;response.body_hash=digest(sanitized.encode())
                response.note+='; credential values removed from saved response'
            if response.note.startswith('Redirected to ') and not response.resolved_url:
                response.state='unknown'
                response.note+='; legacy redirect receipt has no verified final URL; refresh required'
            elif response.status==200 and response.state=='blocked' and 'text/html' in response.headers.get('content-type','') and state_for(200,response.body,response.headers)=='ok':
                response.state='ok'
                response.note+='; saved HTML reclassified after removal of broad CAPTCHA substring blocking; no new request'
            elif response.status==200 and response.state=='ok' and 'text/html' in response.headers.get('content-type','') and state_for(200,response.body,response.headers)=='blocked':
                response.state='blocked'
                response.note+='; saved HTML classified as an access challenge; no new request'
            return response
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return Response(url, 0, "", {}, now(), "unknown", f"Corrupt receipt: {type(exc).__name__}")

    def redact_output(self, value):
        return self.redact_credentials(self.output_redactor(self.record_redactor(value)))

    def log(self, response, cached=False):
        event = dict(url=response.url, status=response.status, state=response.state, note=response.note,
                     cached=cached, body_hash=response.body_hash, fetched_at=response.fetched_at,
                     resolved_url=response.resolved_url,redirects=response.redirects,projection_type=response.projection_type)
        event = self.redact_output(event)
        response._event_redactor = self.redact_output
        response._event = event
        self.events.append(event)
        return response

    async def _request(self, method, url, headers, body, timeout):
        async def read(client):
            async with client.stream(method, url, headers=headers, content=body, timeout=timeout) as stream:
                raw = bytearray()
                async for chunk in stream.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_BODY:
                        return stream.status_code, dict(stream.headers), None
                return stream.status_code, dict(stream.headers), bytes(raw)
        if self.client is not None:
            return await read(self.client)
        from .public_network import public_transport
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False,transport=public_transport()) as client:
            return await read(client)

    def get(self, url, api=False, **kwargs):
        return run_sync(self.async_get(url, api=api, **kwargs))

    def post_json(self, url, payload):
        return run_sync(self.async_post_json(url, payload))

    async def async_post_json(self, url, payload):
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return await self.async_get(url + "#request-sha256=" + digest(body), api=True, _body=body)

    async def async_get_projection(self,url,projector,cache_partition):
        if not re.fullmatch(r'https://haveibeenpwned\.com/api/v3/breachedaccount/range/[A-Fa-f0-9]{6}',url):
            raise ValueError('Private projection transport only accepts the HIBP email hash-range endpoint')
        if not re.fullmatch(r'[a-f0-9]{64}',cache_partition):raise ValueError('Projection cache requires an address-specific SHA-256 partition')
        return await self.async_get(url+'#email-projection='+cache_partition,api=True,_projection=projector)

    async def async_hibp_account(self, address, projector, api_key=None, *, mailbox_authorize=None):
        """Direct breach lookup for the exact mailbox in a delivered-code grant."""
        from .email_verification import normalize_email
        address = normalize_email(address)
        self.authorize()
        grant = (mailbox_authorize or self.authorize)()
        if not isinstance(grant, dict) or grant.get('email') != address:
            raise PermissionError('A matching verified-mailbox grant is required for HIBP account lookup')
        url = 'https://haveibeenpwned.com/api/v3/breachedaccount/' + quote(address, safe='') + '?truncateResponse=false'
        if self._credentials is not None and api_key is not None and api_key!=self.credential('HIBP_API_KEY'):
            raise ValueError('HIBP credentials must match this scan\'s tenant settings')
        key = api_key if api_key is not None else self.credential('HIBP_API_KEY')
        if self.mode == 'live' and (not isinstance(key, str) or not re.fullmatch(r'[A-Fa-f0-9]{32}', key)):
            return self.log(Response(url, 0, '', {}, now(), 'unknown', 'HIBP API key missing or invalid; no request sent'))
        partition = digest(address.lower().encode())
        return await self.async_get(url + '#email-projection=' + partition, api=True,
                                    _projection=projector, _hibp_account=(address, key), _hibp_authorize=mailbox_authorize)

    async def async_hibp_test_account(self, case, projector):
        """Vendor-owned public test fixtures only; never grants mailbox ownership."""
        if case not in HIBP_TEST_CASES:raise ValueError('Choose a documented HIBP integration-test case')
        address = case + '@' + HIBP_TEST_DOMAIN
        url = 'https://haveibeenpwned.com/api/v3/breachedaccount/' + quote(address, safe='') + '?truncateResponse=false'
        return await self.async_get(url + '#email-projection=' + digest(address.encode()), api=True,
                                    _projection=projector, _hibp_account=(address, '0'*32), _hibp_test=True)

    async def async_get(self, url, api=False, _redirects=0, _body=None,_projection=None, _no_redirects=False, _hibp_account=None, _hibp_test=False, _hibp_authorize=None):
        if type(_no_redirects) is not bool:raise ValueError('Invalid per-request redirect policy')
        self.authorize()
        if self.redact_credentials(url)!=url:
            return self.log(Response(self.redact_credentials(url),0,'',{},now(),'blocked',
                'Credential-bearing URLs are refused; provider keys belong in headers'))
        p = urlsplit(url)
        hibp_account = False
        if _hibp_account is not None:
            address, account_key = _hibp_account
            grant = (_hibp_authorize or self.authorize)()
            expected = 'https://haveibeenpwned.com/api/v3/breachedaccount/' + quote(address, safe='') + '?truncateResponse=false'
            if _hibp_test:
                allowed = {case + '@' + HIBP_TEST_DOMAIN for case in HIBP_TEST_CASES}
                if _hibp_test is not True or address not in allowed or account_key != '0'*32:
                    raise PermissionError('Public test access is restricted to documented HIBP test addresses')
            elif not isinstance(grant, dict) or grant.get('email') != address:
                raise PermissionError('A matching verified-mailbox grant is required for HIBP account lookup')
            if not _projection or p._replace(fragment='').geturl() != expected:
                raise ValueError('HIBP account projection must bind to the verified mailbox endpoint')
            hibp_account = True
        projection_type = 'hibp-account-breaches' if hibp_account else 'hibp-email-match'
        x_profile=bool(api and p.hostname=='api.x.com' and re.fullmatch(r'/2/users/by/username/[A-Za-z0-9_]{1,15}',p.path))
        vimeo_profile=bool(api and p.hostname=='api.vimeo.com' and re.fullmatch(r'/users/[0-9]{1,20}',p.path))
        twitch_profile=bool(api and p.hostname=='api.twitch.tv' and p.path=='/helix/users' and re.fullmatch(r'login=[A-Za-z0-9_]{1,25}',p.query))
        if p.hostname=='api.pwnedpasswords.com':
            return self.log(Response(url,0,'',{},now(),'blocked','Password-breach lookup endpoints are outside the email self-audit scope'))
        hibp_range=bool(p.hostname=='haveibeenpwned.com' and re.fullmatch(r'/api/v3/breachedaccount/range/[A-Fa-f0-9]{6}',p.path))
        if p.hostname in ('haveibeenpwned.com','api.haveibeenpwned.com') and p.path.casefold().startswith('/api/v3/breachedaccount') and not ((hibp_range or hibp_account) and _projection):
            return self.log(Response(url,0,'',{},now(),'blocked','Only privacy-filtered email hash-range lookup is permitted; direct-email lookup is refused'))
        if _projection and not (hibp_range or hibp_account):raise ValueError('Email projection cannot be redirected to another endpoint')
        discord_self = api and p.hostname == 'discord.com' and p.path in (
            '/api/v10/users/@me', '/api/v10/users/@me/connections')
        xbox_profile = api and p.hostname == 'profile.xboxlive.com' and p.path == '/users/batch/profile/settings' and _body is not None
        existing = self.cached(url)
        if _no_redirects and existing and (existing.redirects or
            (existing.resolved_url and existing.resolved_url!=p._replace(fragment='').geturl())):
            existing=None
        if _projection and existing and existing.projection_type!=projection_type:existing=None
        if existing:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(existing.fetched_at)).total_seconds()
            except (ValueError, TypeError):
                age = float("inf")
            if self.mode == "offline" or (not (discord_self or xbox_profile or vimeo_profile or twitch_profile) and age < self.ttl and existing.state in ("ok", "absent")):
                return self.log(existing, True)
        if twitch_profile and (not re.fullmatch(r'[A-Za-z0-9._~+/=-]{10,4096}',self.credential('TWITCH_ACCESS_TOKEN')) or not re.fullmatch(r'[A-Za-z0-9]{5,128}',self.credential('TWITCH_CLIENT_ID'))):
            return self.log(Response(url,0,'',{},now(),'blocked','BLOCKED-AUTH: TWITCH_ACCESS_TOKEN and matching TWITCH_CLIENT_ID required; no request sent'))
        if vimeo_profile and not re.fullmatch(r'[A-Za-z0-9._~+/=-]{10,4096}',self.credential('VIMEO_ACCESS_TOKEN')):
            return self.log(Response(url,0,'',{},now(),'blocked','BLOCKED-AUTH: VIMEO_ACCESS_TOKEN missing or invalid; no request sent'))
        if discord_self and not re.fullmatch(r'[A-Za-z0-9._~+/=-]{10,4096}',self.credential('DISCORD_OAUTH_TOKEN')):
            return self.log(Response(url,0,'',{},now(),'blocked',
                'BLOCKED-AUTH: DISCORD_OAUTH_TOKEN missing or invalid; owner OAuth2 identify connections scopes required; no request sent'))
        if xbox_profile and not re.fullmatch(r'XBL3\.0 x=[^\r\n;]+;[^\r\n]+', self.credential('XBOX_AUTHORIZATION')):
            return self.log(Response(url, 0, '', {}, now(), 'unknown', 'XBOX_AUTHORIZATION is missing or invalid; Xbox profile lookup was not attempted'))
        if x_profile and not re.fullmatch(r'[A-Za-z0-9%._~+/=-]{10,4096}',self.credential('X_BEARER_TOKEN')):
            return self.log(Response(url,0,'',{},now(),'blocked','BLOCKED-AUTH: X_BEARER_TOKEN missing or invalid; no request sent'))
        if self.mode == "offline":
            # A denied page has no destination HTTP response to cache. Replay
            # its access decision from the actual saved robots response instead
            # of turning a known denial into a missing destination receipt.
            if not api and p.path!='/robots.txt':
                policy=self.cached(f'{p.scheme}://{p.netloc}/robots.txt')
                if policy:
                    robot=RobotFileParser()
                    if policy.state=='ok':robot.parse(policy.body.splitlines())
                    elif policy.state=='absent':robot.parse([])
                    else:robot=None
                    if robot is None or not robot.can_fetch(AGENT,url):
                        self.log(policy,True)
                        note='robots.txt inaccessible; page not fetched' if robot is None else 'robots.txt disallows this URL'
                        decision=Response(url,0,'',{},policy.fetched_at,'unknown' if robot is None else 'blocked',
                            note+'; replayed policy '+policy.url+' SHA-256 '+policy.body_hash)
                        # A replay-derived access decision is not a new HTTP
                        # receipt. Keep it local to this transport so ablation
                        # variants read the same immutable response corpus.
                        self.policy_decisions[url]=decision
                        return self.log(decision,True)
            return self.log(Response(url, 0, "", {}, now(), "unknown", "Offline receipt missing; no network attempted"))
        if self.exhaustion_reason():
            return self.log(Response(url, 0, "", {}, now(), "unknown", self.exhaustion_reason() or "Request not dispatched"))
        try:
            await asyncio.to_thread(check_public, url)
        except (ValueError, OSError) as exc:
            return self.log(Response(url, 0, "", {}, now(), "blocked", str(exc)))
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if not api and p.path != "/robots.txt":
            async with self._lock(origin, robots=True):
                if origin not in self.robots:
                    rr = await self.async_get(origin + "/robots.txt", api=True)
                    robot = RobotFileParser()
                    if rr.state == "ok":
                        robot.parse(rr.body.splitlines())
                    elif rr.state == "absent":
                        robot.parse([])
                    else:
                        return self.log(Response(url, 0, "", {}, now(), "unknown", self.exhaustion_reason() or "robots.txt inaccessible; page not fetched"))
                    self.robots[origin] = robot
            if not self.robots[origin].can_fetch(AGENT, url):
                return self.log(Response(url, 0, "", {}, now(), "blocked", "robots.txt disallows this URL"))
        headers = {"User-Agent": AGENT, "Accept": "application/json" if api else "text/html,application/xhtml+xml,text/plain"}
        if vimeo_profile:headers['Authorization']='Bearer '+self.credential('VIMEO_ACCESS_TOKEN')
        if twitch_profile:headers.update({'Authorization':'Bearer '+self.credential('TWITCH_ACCESS_TOKEN'),'Client-Id':self.credential('TWITCH_CLIENT_ID')})
        if x_profile:headers['Authorization']='Bearer '+self.credential('X_BEARER_TOKEN')
        if hibp_range or hibp_account:
            key=account_key if hibp_account else self.credential('HIBP_API_KEY')
            if not re.fullmatch(r'[A-Fa-f0-9]{32}',key):
                return self.log(Response(url,0,'',{},now(),'unknown','A HIBP email-range-enabled subscription key is not configured'))
            headers['hibp-api-key']=key
        if _body is not None:
            headers["Content-Type"] = "application/json"
        for host, variable, header, prefix in (
            ("api.groq.com", "GROQ_API_KEY", "Authorization", "Bearer "),
            ("api.tavily.com", "TAVILY_API_KEY", "Authorization", "Bearer "),
            ("api.search.brave.com", "BRAVE_SEARCH_API_KEY", "X-Subscription-Token", "")):
            if p.hostname == host:
                key = self.credential(variable)
                if not key:
                    return self.log(Response(url, 0, "", {}, now(), "unknown", variable + " is not set"))
                headers[header] = prefix + key
        if p.hostname == "api.github.com":
            headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
            if self.credential("GITHUB_TOKEN"):
                headers["Authorization"] = "Bearer " + self.credential("GITHUB_TOKEN")
        if p.hostname=="api.gravatar.com" and self.credential("GRAVATAR_API_KEY"):
            headers["Authorization"]="Bearer "+self.credential("GRAVATAR_API_KEY")
        if discord_self:
            headers['Authorization'] = 'Bearer ' + self.credential('DISCORD_OAUTH_TOKEN')
        if xbox_profile:
            headers.update({'Authorization':self.credential('XBOX_AUTHORIZATION'), 'x-xbl-contract-version':'2'})
        result, redirect = None, None
        async with self._lock(p.hostname):
            remaining = self.cooldown_remaining(p.hostname)
            if remaining > 0:
                return self.log(Response(url, 0, '', {'retry-after': str(int(remaining) + 1)}, now(),
                    'rate_limited', 'Provider cooldown active; no request attempted for another query'))
            attempt_limit = 4 if hibp_account else self.max_attempts
            for attempt in range(attempt_limit):
                self.authorize()
                if hibp_account and not _hibp_test and _hibp_authorize:
                    current_grant=_hibp_authorize()
                    if not isinstance(current_grant,dict) or current_grant.get('email') != address:
                        raise PermissionError('Mailbox grant changed before HIBP request')
                if self.exhaustion_reason():
                    break
                interval = 6.2 if p.hostname == "api.github.com" and p.path.startswith("/search/") else 1.1
                interval=max(interval,self.minimum_intervals.get(p.hostname,self.minimum_intervals.get("*",0)))
                if hibp_account:interval=max(interval,1.5)
                robot = self.robots.get(origin)
                interval = max(interval, (robot.crawl_delay(AGENT) or 0) if robot else 0)
                delay = max(0, interval - (time.monotonic() - self.last.get(p.hostname, 0)))
                if delay > 30:
                    result = Response(url, 0, "", {}, now(), "rate_limited", "Published crawl delay exceeds run wait budget")
                    break
                if delay:
                    await asyncio.sleep(min(delay,max(0,self.time_limit-(time.monotonic()-self.started))))
                self.authorize()
                if hibp_account and not _hibp_test and _hibp_authorize:
                    current_grant=_hibp_authorize()
                    if not isinstance(current_grant,dict) or current_grant.get('email') != address:
                        raise PermissionError('Mailbox grant changed before HIBP request')
                if self.exhaustion_reason():
                    break
                if self.before_request is not None:
                    from .quota import QuotaExceeded
                    try:
                        await asyncio.to_thread(self.before_request,'POST' if _body else 'GET',p._replace(fragment='').geturl())
                    except QuotaExceeded as exc:
                        self._stop_reason=str(exc)
                        return self.log(Response(url,0,'',{},now(),exc.state,self._stop_reason))
                self.last[p.hostname] = time.monotonic()
                self.used += 1
                started_at=now()
                request_hash=digest(_body) if _body is not None else None
                try:
                    status, all_headers, raw = await self._request("POST" if _body else "GET",
                        p._replace(fragment="").geturl(), headers, _body, min(40 if p.hostname == "api.groq.com" else self.request_timeout,max(.01,self.time_limit-(time.monotonic()-self.started))))
                    rh = {k.lower(): v for k, v in all_headers.items() if k.lower() in
                          ("content-type", "location", "retry-after", "x-ratelimit-reset", "x-ratelimit-remaining")}
                    self.http_attempts.append(self.redact_output(dict(self.request_context.get(),method='POST' if _body else 'GET',
                        url=p._replace(fragment='').geturl(),status=status,started_at=started_at,fetched_at=now(),
                        request_body_sha256=request_hash,rate_limit_headers={k:v for k,v in rh.items() if k in ('retry-after','x-ratelimit-reset','x-ratelimit-remaining')})))
                    if status in (301, 302, 303, 307, 308):
                        redirect = (status, rh)
                        break
                    body = raw.decode("utf-8", errors="replace") if raw is not None else ""
                    if _projection:
                        note=('Verified-mailbox breach metadata only; unused response fields discarded before storage' if hibp_account else
                              'Privacy-filtered projection of the matching HIBP row; the full range response and nonmatching records were discarded before hashing or storage')
                        malformed=False
                        try:body=_projection(body) if status==200 and raw is not None else ''
                        except (ValueError,TypeError,KeyError):body='';malformed=True
                        raw=None
                        result=Response(url,status,body,rh,now(),'malformed' if malformed else state_for(status,body,rh),note,
                            projection_type=projection_type)
                    else:
                        result = Response(url, status, body, rh, now(), state_for(status, body, rh),
                                          "Response body exceeds size limit" if raw is None else "")
                except (httpx.HTTPError, OSError, TimeoutError) as exc:
                    self.http_attempts.append(self.redact_output(dict(self.request_context.get(),method='POST' if _body else 'GET',
                        url=p._replace(fragment='').geturl(),status=0,started_at=started_at,fetched_at=now(),
                        request_body_sha256=request_hash,rate_limit_headers={},error=type(exc).__name__)))
                    result = Response(url, 0, "", {}, now(), "unavailable", type(exc).__name__)
                if result.state not in ("rate_limited", "unavailable") and not (
                    result.status == 403 and result.headers.get("x-ratelimit-remaining") == "0"):
                    break
                wait = 2 ** attempt
                if hibp_account:wait=max(wait,1.5)
                retry = result.headers.get("retry-after")
                try:
                    if retry:
                        wait = max(wait, float(retry) if retry.isdigit() else
                                   (parsedate_to_datetime(retry) - datetime.now(timezone.utc)).total_seconds())
                    if result.headers.get("x-ratelimit-reset"):
                        wait = max(wait, float(result.headers["x-ratelimit-reset"]) - time.time())
                except (ValueError, TypeError, OverflowError):
                    result.note = "Malformed rate-limit header; bounded exponential backoff applied"
                if wait > 20 or attempt == attempt_limit-1:
                    if (result.state == 'rate_limited' or (result.status == 403 and result.headers.get('x-ratelimit-remaining') == '0')) and wait > 0:
                        self.remember_cooldown(p.hostname, wait)
                    result.note = "Required backoff exceeds run wait budget, or retries exhausted; observation incomplete"
                    break
                await asyncio.sleep(max(0, wait))
        if redirect:
            status, rh = redirect
            target = urljoin(url, rh.get("location", ""))
            step=dict(source_url=p._replace(fragment='').geturl(),target_url=target,status=status,followed=False)
            if _no_redirects or not self.follow_redirects or discord_self or xbox_profile or _projection or x_profile or vimeo_profile or twitch_profile:
                result = Response(url, status, '', rh, now(), 'blocked', 'Endpoint redirect refused by request policy' if _no_redirects or not self.follow_redirects else 'Authenticated endpoint redirect refused')
            elif _redirects >= 3 or not rh.get("location"):
                result = Response(url, status, "", rh, now(), "unknown", "Redirect limit or invalid redirect")
            elif _body and urlsplit(target).hostname != p.hostname:
                result = Response(url, status, "", rh, now(), "blocked", "Cross-origin POST redirect refused")
            else:
                rr = await self.async_get(target, api=api, _redirects=_redirects + 1,
                                          _body=None if status == 303 else _body,_no_redirects=_no_redirects)
                result = Response(url, rr.status, rr.body, rr.headers, rr.fetched_at, rr.state,
                                  f"Redirected to {target}; {rr.note}")
                step['followed']=bool(rr.status)
                result.resolved_url=rr.resolved_url
                result.redirects=[step,*rr.redirects]
            if not result.redirects:
                result.redirects=[step]
        result = result or Response(url, 0, "", {}, now(), "unknown", self.exhaustion_reason() or "Request not dispatched")
        if not result.resolved_url and result.status:
            result.resolved_url=p._replace(fragment='').geturl()
        result.request_body = _body.decode() if _body else ""
        self.put(result)
        return self.log(result)


def search_url(query):
    return "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": query, "count": 10})


def groq_search_payload(query):
    return {"model": os.getenv("GROQ_SEARCH_MODEL", "openai/gpt-oss-20b"),
            "messages": [{"role": "system", "content":
                "Use browser.search exactly once. Copy the entire user message into its query argument verbatim, "
                "including every double quote; do not remove quotes, expand or rewrite the query. "
                "Search the general public web. Omit the optional source filter; never set source to news. "
                "Return at most ten relevant source URLs. "
                "Search once; do not open individual pages. Do not infer identity or invent account links."},
                {"role": "user", "content": query}],
            "tools": [{"type": "browser_search"}], "tool_choice": "required",
            "reasoning_effort": "low", "max_completion_tokens": 2048}
