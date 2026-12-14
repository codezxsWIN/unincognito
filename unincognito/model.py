from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from functools import lru_cache
import json
import math
import re
from urllib.parse import urlsplit, urlunsplit, unquote
import tldextract

# Bundled PSL snapshot: scoring must never make an unbudgeted network request or
# depend on a mutable user cache. Private suffixes keep separate hosted tenants
# from becoming one publisher merely because they share github.io/blogspot.com.
_suffix_extractor=tldextract.TLDExtract(cache_dir=None,suffix_list_urls=(),include_psl_private_domains=True)

MECHANISMS = ("handle", "crosslink", "email", "proof", "domain")
# Fixed natural-log likelihood-ratio weights. No API, environment, configuration
# file or generated model response can change this table.
PRIOR_LOG_ODDS = -2.0
WEIGHTS = {"seed": 1.10, "context": 2.50, "handle": 2.00,
           "crosslink": 3.00, "email": 3.20, "proof": 4.00, "domain": 2.80}
TIER_WEIGHTS = {
    'self_declaration_plus_fetch_confirmation': 5.0,
    'verified_cryptographic_proof': 4.0,
    'self_declaration_plus_handle_match': 3.5,
    'bio_link_plus_fetch_confirmation': 3.0,
    'platform_field': 2.0,
    'search_result_plus_fetch_confirmation': 1.5,
    'handle_match_alone': 0.6,
    'name_match_alone': 0.2,
}
# An archived link is an actual historical observation but may no longer be
# published. This fixed multiplier reduces its support without asserting that
# a currently inaccessible destination is absent.
HISTORICAL_LINK_DISCOUNT = 0.5


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value: bytes):
    return sha256(value).hexdigest()


@lru_cache(maxsize=8192)
def canonical(url: str) -> str:
    p = urlsplit(url.strip())
    original_host = (p.hostname or "").lower()
    host = original_host.removeprefix("www.")
    host = {"twitter.com": "x.com"}.get(host, host)
    host = {"old.reddit.com": "reddit.com", "m.reddit.com": "reddit.com",
            "m.youtube.com": "youtube.com"}.get(host, host)
    # LinkedIn documents country-code aliases for public /in/ profile URLs:
    # https://www.linkedin.com/help/linkedin/answer/a522735
    if re.fullmatch(r'[a-z]{2}\.linkedin\.com',host) and re.fullmatch(r'/in/[^/]+/?',p.path):
        host='linkedin.com'
    supported = host in {'github.com','gitlab.com','keybase.io','x.com','linkedin.com','medium.com',
                        'reddit.com','youtube.com','discord.com','steamcommunity.com','open.spotify.com',
                        'twitch.tv','stackoverflow.com','wattpad.com','instagram.com','linktr.ee','pinterest.com'}
    if p.scheme not in ("http", "https") or not host or p.username or p.password:
        raise ValueError("Expected a public HTTP(S) URL without credentials")
    if p.port not in (None, 80, 443):
        raise ValueError("Only public web ports 80 and 443 are allowed")
    if host=='lobste.rs' and re.fullmatch(r'/~[A-Za-z0-9][A-Za-z0-9_-]{0,24}/?',p.path):
        # The published user controller resolves names case-insensitively.
        # Keep article/API/retired /u/ URLs outside this account-only contract.
        return urlunsplit(('https','lobste.rs',p.path.rstrip('/').lower(),'',''))
    if host=='bandcamp.com':
        from .platform_registry import identify_profile
        registered=identify_profile(url)
        if registered and registered[0].id=='bandcamp':
            return 'https://bandcamp.com/'+registered[1].casefold()
    if not supported:
        # Registry-routed profile hosts explicitly accept their www alias.
        # Apply that contract only to recognized account URLs, never arbitrary
        # resources whose host/query/route may identify different content.
        if original_host.startswith('www.'):
            from .platform_registry import identify_profile
            if identify_profile(url):original_host=original_host.removeprefix('www.')
        # An arbitrary website is not a known profile-routing contract. Query
        # parameters, encoded separators, host aliases and SPA routes may identify
        # different resources; do not merge them by inventing equivalence.
        path = '' if p.path in ('','/') else p.path
        netloc=original_host
        default=80 if p.scheme=='http' else 443
        if p.port and p.port!=default:
            netloc+=':'+str(p.port)
        fragment=p.fragment if p.fragment.startswith(('/','!/')) else ''
        return urlunsplit((p.scheme,netloc,path,p.query,fragment))
    path = re.sub("/+", "/", unquote(p.path)).rstrip("/")
    if host == "medium.com" and path.startswith("/@"):
        medium_parts=path.strip('/').split('/')
        if len(medium_parts)==1 or (len(medium_parts)==2 and medium_parts[1] in ('followers','following','about')):
            path = "/" + medium_parts[0]
    parts = path.strip("/").split("/")
    if host == 'stackoverflow.com' and len(parts) in (2,3) and parts[0]=='users' and parts[1].isdigit():
        path='/users/'+parts[1]
    if host == "reddit.com" and len(parts) >= 2 and parts[0].lower() in ("u", "user"):
        # Normalize account tabs, never comment/permalink URLs into identities.
        if len(parts) == 2 or (len(parts) == 3 and parts[2] in ("submitted", "comments", "about")):
            path = "/user/" + parts[1].lower()
    if host == "youtube.com":
        if parts[0].startswith("@") and (len(parts) == 1 or
            (len(parts) == 2 and parts[1] in ("about", "videos", "shorts", "streams", "featured"))):
            path = "/" + parts[0]
        elif parts[0] in ("channel", "c", "user") and (len(parts) == 2 or
            (len(parts) == 3 and parts[2] in ("about", "videos", "shorts", "streams", "featured"))):
            path = "/" + "/".join(parts[:2])
    if host in ("github.com", "gitlab.com", "keybase.io", "x.com", "linkedin.com"):
        path = path.lower()
    # Profile identities ignore tracking queries. Fetch URLs retain their full query.
    return urlunsplit(("https", host, path, "", ""))


@lru_cache(maxsize=8192)
def identity(url):
    url = canonical(url)
    p = urlsplit(url)
    parts = p.path.strip("/").split("/")
    host = p.hostname
    if host == 'stackoverflow.com' and len(parts)==2 and parts[0]=='users' and re.fullmatch(r'[1-9][0-9]*',parts[1]):
        return 'stackoverflow',parts[1]
    if host == "reddit.com" and len(parts) == 2 and parts[0] == "user":
        if re.fullmatch(r"[A-Za-z0-9_-]{3,30}", parts[1]):
            return "reddit", parts[1]
    if host == "youtube.com":
        if len(parts) == 1 and re.fullmatch(r"@[\w.\-·]{3,100}", parts[0], re.UNICODE):
            return "youtube", parts[0][1:]
        if len(parts) == 2 and parts[0] in ("channel", "c", "user") and re.fullmatch(r"[\w.-]{1,100}", parts[1]):
            return "youtube", parts[1]
    if host == "discord.com" and len(parts) == 2 and parts[0] == "users" and re.fullmatch(r'[0-9]{15,22}', parts[1]):
        return "discord", parts[1]
    if host == "steamcommunity.com" and len(parts) == 2 and parts[0] in ('profiles', 'id'):
        if re.fullmatch(r'[A-Za-z0-9_-]{1,100}', parts[1]):
            return "steam", parts[1]
    if host == "open.spotify.com" and len(parts) == 2 and parts[0] == 'user':
        if re.fullmatch(r'[A-Za-z0-9_-]{1,100}', parts[1]):
            return "spotify", parts[1]
    if host == 'twitch.tv' and len(parts) == 1 and re.fullmatch(r'[A-Za-z0-9_]{1,25}', parts[0]):
        if parts[0] not in ('directory', 'downloads', 'settings', 'search', 'videos', 'subscriptions'):
            return "twitch", parts[0]
    if host in ("github.com", "gitlab.com", "keybase.io", "x.com") and len(parts) == 1:
        if re.fullmatch(r"[A-Za-z0-9_\-.]{1,60}", parts[0]) and parts[0] not in {
            "login", "signup", "explore", "search", "settings", "about", "features", "pricing", "home", "intent"}:
            return host.split(".")[0], parts[0]
    if host == "linkedin.com" and len(parts) == 2 and parts[0] == "in":
        return "linkedin", parts[1]
    if host == "medium.com" and len(parts) == 1 and parts[0].startswith("@"):
        if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", parts[0][1:]):
            return "medium", parts[0][1:]
    if host == "wattpad.com" and len(parts) == 2 and parts[0] == "user":
        if re.fullmatch(r"[A-Za-z0-9_-]{1,100}", parts[1]):
            return "wattpad", parts[1]
    if host in ("instagram.com", "linktr.ee", "pinterest.com") and len(parts) == 1:
        if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", parts[0]) and parts[0] not in {
            "explore", "accounts", "search", "login", "signup", "about", "help", "settings"}:
            return host.split(".")[0], parts[0]
    from .platform_registry import identify_profile
    registered=identify_profile(url)
    if registered:
        entry,handle=registered
        return entry.id,handle
    if len(parts) == 1 and re.fullmatch(r'@[A-Za-z0-9_]{1,64}', parts[0]):
        return 'federated', parts[0][1:]
    return "web", host or ""


@lru_cache(maxsize=8192)
def source_group(url):
    """One profile and all its API projections form one scoring source."""
    p = urlsplit(url)
    if p.hostname == "api.github.com" and p.path.startswith("/users/"):
        return "https://github.com/" + p.path.split("/")[2].lower()
    if p.hostname == "keybase.io" and "/user/lookup.json" in p.path:
        from urllib.parse import parse_qs
        q = parse_qs(p.query)
        if q.get("usernames"):
            return "https://keybase.io/" + q["usernames"][0].lower()
    from .platform_registry import platforms
    for platform in platforms():
        if platform.id=='mastodon' and p.hostname in platform.options.get('instances',()) and p.path=='/api/v1/accounts/lookup':
            from urllib.parse import parse_qs
            accounts=parse_qs(p.query).get('acct',[])
            if len(accounts)==1 and re.fullmatch(platform.handle_pattern,accounts[0]):
                return 'https://'+p.hostname+'/@'+accounts[0].casefold()
        template=platform.probe_endpoint
        if '{handle}' not in template:continue
        pattern=re.escape(template).replace(re.escape('{handle}'),r'([^/?&#]+)')
        matched=re.fullmatch(pattern,url)
        if matched:
            handle=unquote(matched[1])
            if not platform.case_sensitive:handle=handle.casefold()
            return platform.profile_url.format(handle=handle)
    return canonical(url)


@lru_cache(maxsize=8192)
def registrable_domain(url):
    """Use the bundled ICANN suffix rules for a registration lookup, without IO."""
    host=urlsplit(url).hostname
    if not host:raise ValueError('Expected a public domain URL')
    host=host.rstrip('.').encode('idna').decode('ascii').lower()
    suffix=_suffix_extractor(host,include_psl_private_domains=False)
    domain=suffix.top_domain_under_public_suffix
    if not domain:raise ValueError('No registrable domain in URL')
    return domain


def source_family(url):
    """Group projections of one account and pages of one personal origin."""
    if url.startswith('subject:'):return 'operator-input'
    from urllib.parse import parse_qs
    p = urlsplit(url)
    q = parse_qs(p.query)
    if p.hostname == "api.github.com" and p.path == "/search/commits":
        match = re.search(r"(?:^|\s)author:([\w-]+)", q.get("q", [""])[0])
        if match:
            return "https://github.com/" + match[1].lower()
    if p.hostname == "gitlab.com" and p.path.startswith("/api/v4/users") and q.get("username"):
        return "https://gitlab.com/" + q["username"][0].lower()
    value = source_group(url)
    parsed = urlsplit(value)
    if parsed.hostname=='medium.com' and parsed.path.startswith('/@'):
        return 'https://medium.com/'+parsed.path.strip('/').split('/')[0]
    platform, handle = identity(value)
    if platform != "web":
        from .platform_registry import identify_profile
        registered=identify_profile(value)
        if registered:
            entry,alias=registered
            if not entry.case_sensitive:alias=alias.casefold()
            if entry.id=='bandcamp' and parsed.hostname=='bandcamp.com':return 'https://bandcamp.com/'+alias
            if entry.options.get('instances'):
                return urlsplit(entry.profile_url.format(handle=alias))._replace(netloc=parsed.hostname).geturl()
            return entry.profile_url.format(handle=alias)
        return value
    if parsed.hostname in {"github.com", "gitlab.com", "keybase.io", "x.com", "linkedin.com",
                           "linktr.ee", "about.me", "beacons.ai"}:
        parts = parsed.path.strip("/").split("/")
        return f"https://{parsed.hostname}" + ('/'+parts[0] if parts and parts[0] else '')
    host=parsed.hostname or ''
    suffix=_suffix_extractor(host)
    family_host=suffix.top_domain_under_public_suffix or host
    return f"https://{family_host}"


@dataclass
class Evidence:
    parent: str
    target: str
    mechanism: str
    source_url: str
    quote: str
    source_hash: str
    hop: int
    detail: str = ""
    hard: bool = False
    group: str = ""
    fetched_at: str = ""
    content_hash: str = ""
    connection: dict = field(default_factory=dict)
    observation_type: str = 'direct_public_response'
    type: str = ''
    strength_tier: str = ''

    def __post_init__(self):
        if self.mechanism not in (*MECHANISMS, "seed", "context"):
            raise ValueError("Unknown mechanism")
        if not self.quote or not self.source_url or not self.source_hash:
            raise ValueError("Evidence requires quote, source URL and recorded body hash")
        # Search snippets come from the search service, not from a fetched
        # destination. Normalise even legacy records that stored the result
        # URL as their source group, so scoring cannot invent independence or
        # merge indexed snippets with the actual destination's own response.
        if self.observation_type in ('search_provider_record', 'native_platform_search'):
            self.group = source_group(self.source_url)
        else:
            self.group = self.group or source_group(self.source_url)

    @property
    def id(self):
        return digest(json.dumps(asdict(self), sort_keys=True).encode())[:20]


@dataclass
class Candidate:
    url: str
    platform: str = ""
    handle: str = ""
    hop: int = 0
    name: str = ""
    text: str = ""
    state: str = "pending"
    score: float = 0.0
    tier: str = "possible"
    explanation: str = "Awaiting evidence"
    evidence: list[Evidence] = field(default_factory=list)
    expanded: bool = False
    calculation: dict = field(default_factory=dict)
    provided_seed: bool = False
    facts: list = field(default_factory=list)
    observed_urls: list[str] = field(default_factory=list)
    probe_urls: list[str] = field(default_factory=list)
    fetch_url: str = ''
    operator_decision: str = ''
    namesake_status: str = ''
    namesake_reason: str = ''
    labels: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.url = canonical(self.url)
        self.platform, self.handle = identity(self.url)


def score(candidate: Candidate, parent_scores: dict[str, float]):
    """Log-odds evidence aggregation with explicit independence and tier gates.

    Weights are heuristic log likelihood ratios, not fitted/calibrated empirical
    probabilities. Parent support and hop decay attenuate each contribution.
    """
    if candidate.namesake_status=='excluded':
        candidate.score,candidate.tier=0.0,'rejected'
        candidate.explanation='Excluded by the namesake check: neither name nor context matched; not proof of account absence.'
        candidate.calculation=dict(model='namesake-exclusion',final_support=0.0,independent_sources=0,hard_sources=0)
        return
    if candidate.operator_decision == 'excluded':
        candidate.score, candidate.tier = 0.0, 'rejected'
        candidate.explanation = 'Excluded by the operator before deeper scanning; this is a scope decision, not proof of account absence.'
        candidate.calculation = dict(model='operator-scope-exclusion',final_support=0.0,independent_sources=0,hard_sources=0)
        return
    if candidate.provided_seed and candidate.state == "ok":
        candidate.score, candidate.tier = 1.0, "seed"
        candidate.explanation = "Operator-provided starting account. Anchor support 1.0 identifies the scan's starting point; it is not a verified human-identity claim."
        candidate.calculation = dict(model="provided-seed-anchor", final_support=1.0,
                                     identity_probability=None, source_url=candidate.url)
        return
    by_source = {}
    # Union source URL aliases and identical-content copies transitively.
    groups = {}
    def root(x):
        groups.setdefault(x, x)
        if groups[x] != x:
            groups[x] = root(groups[x])
        return groups[x]
    for e in candidate.evidence:
        a, b = root("url:" + source_family(e.group)), root("body:" + (e.content_hash or e.source_hash))
        groups[a] = b
    hard_sources = set()
    for e in candidate.evidence:
        # Self-references cannot strengthen the identity that authorized fetching them.
        if e.parent == candidate.url:
            continue
        parent = max(0.0, min(1.0, parent_scores.get(e.parent, 0.0)))
        decay = 0.93 ** max(0, e.hop - 1)
        historical_discount = HISTORICAL_LINK_DISCOUNT if e.observation_type == 'historical_archive' else 1.0
        tier=e.strength_tier
        if tier=='verified_cryptographic_proof' and (e.mechanism!='proof' or not e.hard):
            tier='platform_field'
        if tier not in TIER_WEIGHTS:
            if e.mechanism=='handle':tier='handle_match_alone'
            elif e.mechanism=='proof' and e.hard:tier='verified_cryptographic_proof'
            elif e.observation_type in ('search_provider_record','native_platform_search'):
                tier='search_result_plus_fetch_confirmation' if candidate.state=='ok' else 'name_match_alone'
            elif e.mechanism in ('seed','context'):tier='name_match_alone' if e.mechanism=='seed' else 'platform_field'
            else:tier='platform_field'
        weight=TIER_WEIGHTS[tier]
        contribution = weight * historical_discount * decay * parent
        key = root("url:" + source_family(e.group))
        if contribution > by_source.get(key, {}).get("contribution", 0):
            by_source[key] = dict(family=source_family(e.group), source_url=e.source_url,
                                  mechanism=e.mechanism, tier=tier, weight=weight, historical_discount=historical_discount,
                                  hop=e.hop, hop_decay=decay, parent_support=parent,
                                  contribution=contribution)
        if e.hard and e.observation_type != 'historical_archive' and e.mechanism in MECHANISMS and parent >= 0.55:
            hard_sources.add(key)
    log_odds = PRIOR_LOG_ODDS + sum(row["contribution"] for row in by_source.values())
    raw = 1 / (1 + math.exp(-max(-700, min(700, log_odds)))) if by_source else 0.0
    candidate.calculation = dict(model="log-odds-v1", prior_log_odds=PRIOR_LOG_ODDS,
                                 families=list(by_source.values()), independent_sources=len(by_source),
                                 hard_sources=len(hard_sources), log_odds=log_odds,
                                 sigmoid_support=raw, caps=[])
    if candidate.state == "absent":
        candidate.score, candidate.tier = 0.0, "rejected"
        candidate.explanation = "Authoritative profile endpoint returned not found; evidence retained."
        candidate.calculation.update(final_support=0.0, caps=["authoritative absence: 0"])
        return
    if candidate.state in ("unknown", "blocked", "malformed"):
        raw = min(raw, 0.64)
        candidate.calculation["caps"].append("inaccessible <= 0.64")
    if not hard_sources:
        raw = min(raw, 0.64)
        candidate.calculation["caps"].append("no hard source <= 0.64")
    elif len(hard_sources) < 2:
        raw = min(raw, 0.84)
        candidate.calculation["caps"].append("one hard source <= 0.84")
    candidate.score = round(raw, 4)
    candidate.tier = "high" if raw >= 0.85 and len(hard_sources) >= 2 else (
        "probable" if raw >= 0.65 else "possible")
    candidate.calculation["final_support"] = candidate.score
    terms = " + ".join(f"{row['contribution']:.4f}" for row in by_source.values()) or "0"
    candidate.explanation = (
        f"log_odds = {PRIOR_LOG_ODDS:.4f} + [{terms}] = {log_odds:.4f}; "
        f"sigmoid(log_odds) = {candidate.calculation['sigmoid_support']:.4f}; "
        f"{len(by_source)} distinct sources, {len(hard_sources)} hard sources. "
        "Contribution = fixed log-LR weight × historical discount × 0.93^(hop-1) × parent support. "
        "Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. "
        f"Final support = {candidate.score:.4f}. "
        "This is a heuristic log-odds support index, not a calibrated probability.")


def graph_dict(candidates, *, public_seed=None, public_evidence=()):
    nodes = [asdict(c) for c in candidates.values()]
    edges = []
    for c in candidates.values():
        for e in c.evidence:
            edges.append({"id": e.id, **asdict(e), "confidence": c.score,
                          "explanation": c.explanation})
    if public_seed is not None:
        return _public_evidence_graph(nodes, edges, public_seed, public_evidence)
    return {"nodes": nodes, "edges": edges}


def _public_evidence_graph(existing_nodes, existing_edges, seed, rows):
    """Add typed public observations while retaining the existing graph schema."""
    from collections import deque
    from copy import deepcopy
    from .platform_registry import identify_profile
    from .search_admission import result_admissions, url_key

    rows = list(rows)
    admissions = result_admissions(rows)

    nodes = {node['url']: deepcopy(node) for node in existing_nodes}
    edges = deepcopy(existing_edges)
    evidence = {}
    root = seed['url']

    def add_node(url, kind, *, handle='', fetched=False):
        if not url:
            return None
        matched = identify_profile(url)
        label = handle or (matched[1] if matched else urlsplit(url).hostname or kind.replace('_', ' '))
        node = nodes.setdefault(url, {
            'url': url, 'kind': kind, 'type': kind,
            'platform': matched[0].name if matched else kind.replace('_', ' '),
            'handle': label, 'name': label, 'hop': None,
            'state': 'unverified_lead', 'score': None, 'tier': 'lead',
            'explanation': 'Public observation awaiting operator review',
            'calculation': {'identity_probability': None}, 'evidence': [],
            'provided_seed': False,
        })
        if fetched and not node.get('provided_seed'):
            node.update(kind=kind, type=kind, state='fetched')
        return url

    def url_kind(url, fallback='public_page'):
        return 'public_profile' if identify_profile(url) else fallback

    def handle_node(handle):
        return add_node('handle:' + digest(handle.encode())[:24], 'handle_lead', handle=handle)

    def add_edge(parent, target, kind, record, reason):
        if not parent or not target or parent == target:
            return
        if parent not in nodes:
            add_node(parent, 'handle_lead' if parent.startswith('handle:') else url_kind(parent),
                     handle=record.get('parent_handle',''))
        edge_id = digest(json.dumps([parent, target, kind, record['id']]).encode())[:20]
        if any(edge['id'] == edge_id for edge in edges):
            return
        edges.append({
            'id': edge_id, 'parent': parent, 'target': target,
            'type': kind, 'evidence_id': record['id'], 'reason': reason,
            'explanation': reason, 'source_url': record.get('source_url', ''),
            'source_hash': record['source_hash'], 'hash_basis': record['hash_basis'],
            'quote': record.get('quote', record.get('query', '')),
            'fetched_at': record.get('fetched_at', record.get('at', '')),
            'method': record.get('method', ''),
            'confidence': record.get('confidence', 'unknown'),
        })
        nodes[target]['evidence'].append(deepcopy(record))

    for node in nodes.values():
        node.setdefault('kind', url_kind(node['url']))
        node.setdefault('type', node['kind'])
    add_node(root, seed.get('kind', 'public_profile'), handle=seed.get('label', 'Seed'))
    nodes[root].update(deepcopy(seed))
    nodes[root].update(type=nodes[root]['kind'], hop=0, provided_seed=True, state='operator_input')
    for edge in edges:
        edge.setdefault('evidence_id', edge['id'])
        edge.setdefault('reason', edge.get('detail') or edge.get('explanation') or 'Recorded observation')
        edge['type'] = edge.get('type') or {
            'email': 'page_contains_email', 'crosslink': 'profile_publishes_url',
            'handle': 'page_mentions_handle',
        }.get(edge.get('mechanism'), 'search_returned_candidate')
        evidence[edge['evidence_id']] = deepcopy(edge)

    for source in rows:
        record = deepcopy(source)
        record.setdefault('id', digest(json.dumps(record, sort_keys=True, ensure_ascii=False).encode())[:20])
        actual_hash = record.get('source_hash') or record.get('page_hash')
        record['source_hash'] = actual_hash or digest(json.dumps(source, sort_keys=True).encode())
        record['hash_basis'] = record.get('hash_basis', 'response_body' if actual_hash else 'evidence_record')
        evidence[record['id']] = record
        kind = record.get('type', '')
        if kind == 'public_page_rejected_profile' or record.get('admission', {}).get('status') == 'rejected':
            continue
        parent = record.get('parent_url') or (
            'handle:' + digest(record['parent_handle'].encode())[:24] if record.get('parent_handle') else root)
        if kind == 'hibp_breach':
            target = add_node(record['source_url'], 'breach_record', fetched=True)
            add_edge(parent, target, 'search_returned_candidate', record, 'HIBP returned historical breach metadata')
        elif kind == 'gravatar_profile':
            target = add_node(record['source_url'], 'public_profile', fetched=True)
            add_edge(parent, target, 'search_returned_candidate', record, 'Gravatar returned a public profile for the queried hash')
            for url in record.get('profile_urls', []):
                linked = add_node(url, url_kind(url, 'personal_site'))
                add_edge(target, linked, 'profile_publishes_url', record, 'Gravatar profile publishes this URL')
            for candidate in record.get('candidates', []):
                if candidate.get('handle'):
                    linked = handle_node(candidate['handle'])
                    add_edge(target, linked, 'page_mentions_handle', record, 'Published profile URL contains this handle')
        elif kind in ('email_in_public_page', 'public_page'):
            page_url = record.get('page_url') or record['source_url']
            node_kind = ('repository_document' if record.get('content_kind') in ('repository_inventory','repository_readme','reference_document')
                         else 'archived_page' if record.get('archived') else url_kind(page_url))
            target = add_node(page_url, node_kind, fetched=True)
            if record.get('provided_seed'):
                nodes[target]['provided_seed'] = True
            if record.get('namesake_check'):
                check = record['namesake_check']
                nodes[target]['namesake_status'] = record.get('namesake_status', check['decision'])
                nodes[target]['namesake_reason'] = (
                    record['admission']['reason'] if record.get('admission',{}).get('basis')=='shared_published_profile_link'
                    else 'Published context decision: ' + check['decision']
                )
                nodes[target]['facts'] = [deepcopy(check)]
            edge_kind = 'page_contains_email' if kind == 'email_in_public_page' else 'search_returned_candidate'
            add_edge(parent, target, edge_kind, record, 'Fetched page contains the email string' if kind == 'email_in_public_page' else 'Search returned this fetched public page')
            admission = record.get('admission', {})
            if admission.get('basis') == 'shared_published_profile_link':
                nodes[target]['namesake_status'] = 'published_link_candidate'
                for bridge in admission.get('shared_links', []):
                    for origin in rows:
                        origin_url = origin.get('page_url')
                        if not origin_url or origin_url == page_url:
                            continue
                        if not any(link.get('source_url') == bridge.get('source_url') and
                                   url_key(link.get('url')) == url_key(bridge.get('url'))
                                   for link in origin.get('declared_links', [])):
                            continue
                        declaration = next((link for link in admission.get('matching_profile_declarations', [])
                                            if url_key(link.get('url')) == url_key(bridge.get('url'))), None)
                        if declaration:
                            proof = dict(record, quote=declaration['quote'], source_url=declaration['source_url'],
                                         source_hash=declaration['source_hash'], fetched_at=declaration['fetched_at'])
                            proof.update(id=digest((record['id']+origin_url+bridge['url']).encode())[:20],
                                         type='shared_published_account', declarations=[deepcopy(bridge),deepcopy(declaration)])
                            evidence[proof['id']] = proof
                            add_edge(origin_url, target, 'shared_published_account', proof,
                                     'Both fetched profiles publish '+bridge['url']+'; ownership remains unverified')
            handles = list(record.get('extracted_handles', []))
            handles.extend(item['handle'] for item in record.get('extracted_profiles', []) if item.get('handle'))
            for handle in dict.fromkeys(handles):
                linked = handle_node(handle)
                add_edge(target, linked, 'page_mentions_handle', record, 'Fetched page contains this handle-shaped string')
            for url in record.get('platform_links', []):
                linked = add_node(url, url_kind(url))
                add_edge(target, linked, 'profile_publishes_url', record, 'Fetched page publishes this platform URL')
        elif kind=='public_profile_search_lead' and admissions.get(url_key(record['page_url']),{}).get('status')=='search_lead':
            target=add_node(record['page_url'],'search_lead')
            nodes[target].update(state='unverified_search_lead',namesake_status='unverified_search_lead',
                explanation=record['reason'],destination=deepcopy(record['destination']))
            add_edge(parent,target,'search_returned_candidate',record,record['reason'])
        elif kind in ('email_public_page_possible_namesake', 'email_public_page_no_match', 'public_profile_possible_namesake') and record.get('namesake_status'):
            target = add_node(record.get('page_url') or record['source_url'], url_kind(record.get('page_url') or record['source_url']), fetched=True)
            nodes[target].update(namesake_status=record['namesake_status'], state=record['namesake_status'],
                                 namesake_reason=record.get('reason', ''), facts=[deepcopy(record.get('namesake_check') or {})])
            nodes[target]['evidence'].append(deepcopy(record))
        elif kind.endswith('_search_results'):
            for url in record.get('returned_urls', []):
                if admissions.get(url_key(url), {}).get('status') != 'admitted':
                    continue
                target = add_node(url, url_kind(url))
                add_edge(parent, target, 'search_returned_candidate', record, 'Search candidate passed fetched-page admission; identity remains unverified')
        elif kind == 'profile_published_link' and record.get('target_url'):
            target = add_node(record['target_url'], url_kind(record['target_url'], 'personal_site'))
            add_edge(parent, target, 'profile_publishes_url', record, 'Account content publishes this URL; ownership unverified')
        elif kind == 'public_contact':
            target = add_node('contact:' + digest((record['contact_type']+'\n'+record['value']).encode())[:24],
                              'public_contact', handle=record['value'])
            nodes[target].update(contact_type=record['contact_type'], ownership='unverified')
            add_edge(parent, target, 'page_publishes_contact', record, 'Account content publishes this contact string; ownership unverified')
        elif kind in ('self_declaration', 'operator_reviewed') and record.get('target_url'):
            target = add_node(record['target_url'], url_kind(record['target_url']))
            edge_kind = 'profile_declares_account' if kind == 'self_declaration' else 'operator_reviewed'
            add_edge(parent, target, edge_kind, record, 'Published account declaration' if kind == 'self_declaration' else 'Operator recorded a review decision')

    # Depth comes from actual directed edges. Repeated evidence cannot inflate it.
    adjacency = {}
    for edge in edges:
        adjacency.setdefault(edge['parent'], set()).add(edge['target'])
    roots = {root, *(url for url,node in nodes.items() if node.get('provided_seed'))}
    depths, queue = {url:0 for url in roots}, deque(roots)
    while queue:
        parent = queue.popleft()
        for target in adjacency.get(parent, ()):
            if target not in depths:
                depths[target] = depths[parent] + 1
                queue.append(target)
    for url, node in nodes.items():
        node['hop'] = depths.get(url)
    for edge in edges:
        edge['hop'] = depths.get(edge['target'])
    return {'nodes': list(nodes.values()), 'edges': edges, 'evidence': list(evidence.values()), 'seed_url': root}
