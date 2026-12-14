"""Public-web orchestration for email, profile and name seeds."""
from __future__ import annotations

from copy import deepcopy
import time
import uuid

import httpx

from .coverage import coverage_matrix, coverage_summary
from .email_gravatar import check_gravatar
from .email_hibp import breach_evidence, hibp_account_projector
from .email_search import fetch_page_evidence, search_email, search_queries
from .model import graph_dict, now
from .platform_registry import identify_profile
from .wave2_search import discovered_candidates, expand_handles
from . import __version__


class PublicSession:
    """Route a public-profile API read through the scan's accounted transport."""
    def __init__(self, transport):
        self.transport = transport

    async def get(self, url, **kwargs):
        response = await self.transport.async_get(url, api=True, _no_redirects=True)
        return httpx.Response(response.status, content=response.body.encode(),
                              headers=response.headers, request=httpx.Request("GET", url),
                              extensions={"observed_at": response.fetched_at, "source_hash": response.body_hash})


def _seed(engine):
    if engine.email_privacy:
        return dict(url=engine.root, kind="email_seed", identifier=engine.email_privacy.address,
                    email_sha256=engine.email_privacy.sha256, label="Email seed")
    profiles = engine.subject.get("seed_profiles", [])
    if profiles:
        return dict(url=profiles[0], kind="public_profile", label=engine.subject["name"])
    return dict(url=engine.root, kind="name_seed", label=engine.subject["name"])


async def _hibp(engine, address):
    """Reuse the projected transport's four-attempt retry and credential policy."""
    from .email_verification import normalize_email
    address = normalize_email(address)
    def authorize_address():
        subject = engine.store.authorize(engine.subject_id, engine.mode)
        if normalize_email(subject.get("context", {}).get("seed_email", "")) != address:
            raise PermissionError("HIBP address must match this scan's consented email seed")
        return {"email": address}

    response = await engine.net.async_hibp_account(
        address, hibp_account_projector, engine._email_hibp_key,
        mailbox_authorize=authorize_address,
    )
    common = dict(method="hibp", fetched_at=response.fetched_at,
                  source_url="https://haveibeenpwned.com/API/v3#AllBreachesForAnAccount",
                  http_status=response.status, state=response.state,
                  source_hash=response.body_hash, hash_basis="projected_breach_metadata",
                  confidence="unknown")
    if response.status == 200 and response.state == "ok":
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("breaches"), list):
            rows = breach_evidence(data["breaches"], response.fetched_at)
            if rows:
                return [dict(common, **row) for row in rows]
            kind, text = "hibp_not_in_breaches", "HIBP returned an empty breach array"
        else:
            kind, text = "hibp_parse_failure", "Invalid HIBP breach metadata"
    elif response.status == 404:
        kind, text = "hibp_not_in_breaches", "HIBP returned 404 for this email"
    elif response.status == 401:
        kind, text = "hibp_key_invalid", "HIBP API key rejected"
    elif response.status == 429:
        kind, text = "hibp_rate_limited", "HIBP returned 429 after bounded retries"
    elif response.status == 0 and response.note.startswith("HIBP API key missing"):
        kind, text = "hibp_key_missing", "HIBP API key missing or malformed"
    else:
        kind, text = "hibp_request_failed", response.note or f"HIBP returned HTTP {response.status}"
    return [dict(common, type=kind, quote=text, evidence=text)]


async def run_public_scan(engine):
    state = engine.public_web_state = {
        "seed": _seed(engine), "evidence": [],
        "email_wave2_queue": [], "email_wave3_queue": [],
    }
    rows = state["evidence"]
    engine.stage = "Reading public seed evidence"
    engine.emit_progress(force=True)
    if engine.expansion and getattr(engine, 'public_expansion_from', None):
        from .public_expansion import expand_approved_account
        await expand_approved_account(engine, state)
        return public_result(engine, final=True)
    if engine.email_privacy and "email" not in engine.disabled:
        address = engine.email_privacy.address
        rows.extend(await _hibp(engine, address))
        rows.extend(await check_gravatar(address, PublicSession(engine.net)))
        rows.extend(await search_email(address, engine.providers, subject=engine.subject))
    elif engine.email_privacy:
        rows.append(dict(type="channel_skipped", method="email", state="skipped_with_reason",
                         reason="Email channels disabled for this evaluation variant", fetched_at=now()))
    elif engine.subject.get("seed_profiles"):
        observed_names = []
        for url in engine.subject["seed_profiles"]:
            matched = identify_profile(url)
            if matched and matched[0].id == 'github':
                from .public_expansion import _page_rows
                page = await engine.providers.async_profile(url)
                if page.name:
                    observed_names.append(page.name)
                pages = [page]
                if page.response.state == 'ok':
                    pages.extend(await engine.providers.async_profile_content(matched[1]))
                for content in pages:
                    observations, _ = _page_rows(content, url)
                    if observations and observations[0]['type'] == 'public_page':
                        observations[0]['provided_seed'] = True
                        observations[0]['extracted_profiles'].append(dict(handle=matched[1],
                            profile_url=url, extraction='operator_seed_url', platform=matched[0].name))
                    rows.extend(observations)
                if engine.scan_profile == 'deep' and page.response.state == 'ok':
                    ledger = state.setdefault('repository_queue', [])
                    def record_repository(content):
                        observations, _ = _page_rows(content, url)
                        rows.extend(observations)
                        if content.raw.get('content_kind') == 'repository_inventory':
                            for item in content.raw.get('repositories', []):
                                if item['name'].casefold() != matched[1].casefold():
                                    ledger.append(dict(repository=item['full_name'],account_url=url,state='queued'))
                        elif content.raw.get('repository'):
                            for entry in ledger:
                                if entry['repository'] == content.raw['repository']:
                                    entry.update(state=content.response.state,http_status=content.response.status,
                                                 source_url=content.response.url,fetched_at=content.response.fetched_at)
                        engine.stage = 'Reading owned repository content: ' + (content.raw.get('repository') or url)
                        engine.emit_progress(force=True)
                    await engine.providers.async_repository_content(matched[1],deep=True,on_page=record_repository)
                continue
            row = await fetch_page_evidence(url, engine.providers)
            row["provided_seed"] = True
            if matched and row["type"] == "public_page":
                row["extracted_profiles"].append(dict(
                    handle=matched[1], profile_url=url, extraction="operator_seed_url",
                    platform=matched[0].name,
                ))
            rows.append(row)
        from .public_discovery import follow_seed_links, discover_by_identity
        await follow_seed_links(engine, state, page_limit=engine.request_limit if engine.scan_profile == 'deep' else 10)
        if 'seed' not in engine.disabled:
            await discover_by_identity(engine, state, observed_names)
    else:
        from .public_discovery import discover_by_identity
        if 'seed' not in engine.disabled:
            await discover_by_identity(engine, state)
    engine.stage = "Searching published handle leads"
    engine.emit_progress(force=True)
    checkpoint = engine.net.cache.parent / "public-runs" / uuid.uuid4().hex / "wave-queues.json"
    expansion = state["expansion_state"] = {
        "email_wave2_queue": state["email_wave2_queue"],
        "email_wave3_queue": state["email_wave3_queue"], "evidence": [],
    }
    state["queue_checkpoint"] = str(checkpoint)
    await expand_handles(
        discovered_candidates(rows), engine.providers, checkpoint, subject=engine.subject,
        redact=engine.net.redact_output,
        allow_search="handle" not in engine.disabled,
        expansion_state=expansion,
        deep=engine.scan_profile == 'deep',
        on_progress=engine.emit_progress,
    )
    engine.stage = "Finished public-web discovery"
    return public_result(engine, final=True)


def public_result(engine, final=False):
    state = engine.public_web_state
    rows = [*state["evidence"], *state.get("expansion_state", {}).get("evidence", [])]
    graph = graph_dict({}, public_seed=state["seed"], public_evidence=rows)
    previous = getattr(engine, 'public_expansion_from', {}) if engine.expansion else {}
    if previous:
        from .model import _public_evidence_graph
        old_graph = previous['graph']
        seed_url = old_graph.get('seed_url', engine.root)
        seed = next((deepcopy(node) for node in old_graph['nodes'] if node['url'] == seed_url),
                    dict(url=seed_url, kind='name_seed', label=engine.subject['name']))
        graph = _public_evidence_graph(old_graph['nodes'], old_graph.get('edges', []), seed, rows)
        original_edges = {row['id']: row for row in old_graph.get('edges', [])}
        graph['edges'] = [deepcopy(original_edges.get(row['id'], row)) for row in graph['edges']]
        originals = {row['id']: row for row in old_graph.get('evidence', []) if row.get('id')}
        graph['evidence'] = [deepcopy(originals.get(row['id'], row)) for row in graph['evidence']]
    phase_events = [row for row in engine.net.events if not row.get('carried_from_run')]
    if final and engine.net.exhaustion_reason():
        for entry in state.get('repository_queue', []):
            if entry['state'] == 'queued':
                entry.update(state='budget_exhausted',reason=engine.net.exhaustion_reason())
    cells = coverage_matrix(rows, phase_events)
    for queue_name in ('account_expansion_queue', 'seed_link_queue', 'native_discovery_queue'):
        for entry in state.get(queue_name, []):
            if final and entry['state'] == 'queued' and engine.net.exhaustion_reason():
                entry.update(state='budget_exhausted', reason=engine.net.exhaustion_reason())
        cells.extend(coverage_matrix([dict(entry, type='public_page_fetch_result', source_url=entry['url'],
                                          requested=False) for entry in state.get(queue_name, [])
                                      if entry['state'] in ('queued', 'node_limit', 'budget_exhausted', 'skipped_with_reason')], []))
    pending = engine.net.used == 0 and not any(
        row.get("http_status") for row in rows
    ) and engine.mode == "offline"
    status = "pending" if pending else "partial" if engine.net.exhaustion_reason() or any(
        cell["result"] not in ("fetched_with_content", "fetched_no_content", "not_found")
        for cell in cells
    ) else "complete"
    identities = []
    seen = set()
    for row in rows:
        profiles = row.get("extracted_profiles", row.get("candidates", []))
        for profile in profiles:
            handle = profile.get("handle")
            identity = (handle, row.get("source_url", ""), profile.get("platform"))
            if handle and identity not in seen:
                seen.add(identity)
                identities.append(dict(
                    handle=handle, source_url=row.get("source_url", row.get("page_url", "")),
                    evidence_quote=row.get("quote", ""), platform_if_known=profile.get("platform"),
                ))
    result = dict(
        subject_id=engine.subject_id, subject_name=engine.subject["name"],
        subject_context=engine.subject["context"], mode=engine.mode,
        synthetic=engine.subject.get("synthetic", False), public_web_mode=True, scan_profile=engine.scan_profile,
        state=status if final else "loading", stage=engine.stage, created_at=now(),
        requests=engine.net.used, phase_requests=engine.net.used,
        elapsed_seconds=round(time.monotonic() - engine.started, 2),
        search_provider=engine.providers.search_provider,
        engine_version=__version__, engine_source_sha256=engine.code_hash,
        platform_registry_sha256=engine.registry_hash,
        consent_sha256=engine.subject["consent_sha256"], consent_at=engine.subject["consent_at"],
        graph=graph, evidence=graph["evidence"],
        email_discovery_evidence=rows, discovered_identities=identities,
        email_wave2_queue=state["email_wave2_queue"],
        email_wave3_queue=state["email_wave3_queue"],
        coverage_matrix=cells, coverage_summary=coverage_summary(cells, engine.net.used),
        events=engine.net.events, http_attempts=engine.net.http_attempts,
        limits=dict(requests=engine.request_limit, seconds=engine.time_limit, waves=3),
        warning="Seed accepted; no discovery waves run yet" if pending else
                "Public observations and extracted handles require operator review.",
        notes=engine.notes, connections=[], platform_probes=[], platform_searches={},
        email_channels=[], expansion=deepcopy(engine.expansion), expansion_history=deepcopy(engine.expansion_history),
        operator_confirmations=deepcopy(engine.operator_confirmations),
        public_contacts=[*deepcopy(previous.get('public_contacts', [])),
                         *[row for row in rows if row.get('type') == 'public_contact']],
        account_expansion_queue=deepcopy(state.get('account_expansion_queue', [])),
        seed_link_queue=deepcopy(state.get('seed_link_queue', [])),
        repository_queue=deepcopy(state.get('repository_queue', [])),
        supplied_seed_profiles=deepcopy(engine.subject.get('seed_profiles', [])),
        native_discovery_queue=deepcopy(state.get('native_discovery_queue', [])),
        identity_search_queries=deepcopy(state.get('identity_search_queries', [])),
    )
    if previous:
        result['requests'] += previous.get('requests', 0)
        result['email_discovery_evidence'] = [*deepcopy(previous.get('email_discovery_evidence', [])), *rows]
        result['discovered_identities'] = [*deepcopy(previous.get('discovered_identities', [])), *identities]
        carried = [dict(row, carried_from_run=previous.get('run_id'))
                   for row in previous.get('coverage_matrix', [])]
        result['coverage_matrix'] = [*carried, *cells]
        result['coverage_summary'] = coverage_summary(result['coverage_matrix'], result['requests'])
        for key in ('events', 'http_attempts'):
            result[key] = [*[dict(row, carried_from_run=row.get('carried_from_run') or previous.get('run_id'))
                             for row in previous.get(key, [])],
                           *[row for row in result[key] if not row.get('carried_from_run')]]
        expansion = result['expansion']
        expansion.update(requests=engine.net.used,
            new_profile_urls=[node['url'] for node in graph['nodes']
                              if node.get('kind')=='public_profile' and node['url'] not in {n['url'] for n in previous['graph']['nodes']}],
            new_evidence_ids=[row['id'] for row in graph['evidence'] if row['id'] not in originals])
        from .expansion import set_outcome
        set_outcome(result, result['state'])
    result['public_contacts'] = list({row['id']: row for row in result['public_contacts']}.values())
    if engine.email_privacy:
        result = engine.email_privacy.redact(result)
        seed = next(node for node in result["graph"]["nodes"] if node["url"] == engine.root)
        seed["identifier"] = engine.email_privacy.address
        seed["namesake_status"] = "seed_exempt"
    if engine.anonymizer:
        result = engine.anonymizer.result(result)
    return deepcopy(result)
