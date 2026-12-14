"""Bounded expansion through search results and published page links."""
from __future__ import annotations

import json
import asyncio
import os
from pathlib import Path
import re
import tempfile

from .email_search import search_queries
from .platform_registry import identify_profile, platforms
from .model import now


def handle_queries(handle, registry, *, deep=False):
    """Rank compatible handle shapes, then retain registry order for ties."""
    ranked = []
    for index, platform in enumerate(registry):
        if platform.options.get("identifier_kind", "handle") != "handle":
            continue
        if not re.fullmatch(platform.handle_pattern, handle):
            continue
        suffix = platform.options.get("handle_suffix", "")
        shape_rank = 0 if suffix and handle.endswith(suffix) else 1
        domain = platform.hosts[0].removeprefix("*.").removeprefix("www.")
        ranked.append((shape_rank, index, domain))
    domains = list(dict.fromkeys(domain for _, _, domain in sorted(ranked)))
    if not deep:
        domains = domains[:10]
    # Quoting preserves dots, hyphens, underscores and Unicode in the term.
    return [f'"{handle}" site:{domain}' for domain in domains]


def discovered_candidates(rows):
    """Retain the page supporting each handle, including Gravatar links."""
    candidates = []
    rows = list(rows)
    declared = {}
    for row in rows:
        if row.get('type') == 'profile_published_link' and row.get('self_claim'):
            declared.setdefault(row.get('parent_url'), []).append(dict(url=row['target_url'],
                self_claim=True, source_url=row.get('source_url'), source_hash=row.get('source_hash'),
                quote=row.get('quote'), fetched_at=row.get('fetched_at')))
    for row in rows:
        if row.get("type") == "gravatar_profile":
            profiles = row.get("candidates", [])
        elif row.get("type") in ("email_in_public_page", "public_page", "profile_published_link"):
            if row.get("namesake_status") in ("possible_namesake", "excluded"):
                continue
            profiles = row.get("extracted_profiles", [])
        else:
            continue
        for profile in profiles:
            handle = profile.get("handle")
            if not handle:
                continue
            candidates.append({
                "handle": handle,
                "provided_seed": bool(row.get('provided_seed')),
                "identifier_kind": (match[0].options.get('identifier_kind','handle')
                                    if (match := identify_profile(profile.get('profile_url') or '')) else 'handle'),
                "source": row.get("method", "public_web_search"),
                "evidence_type": profile.get("evidence_type", row["type"]),
                "evidence_url": row.get("source_url", row.get("page_url", "")),
                "known_links": [*declared.get(row.get('parent_url', row.get('page_url')), []),
                                *row.get('declared_links', [])],
            })
    return candidates


def _save(path, state):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = stream.name
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


async def expand_handles(candidates, providers, checkpoint_path, registry=None, *, subject=None,
                         redact=lambda value: value, allow_search=True, expansion_state=None, deep=False, on_progress=None):
    """Persist queues before searching and stop expansion after wave three.

    The checkpoint belongs to this scan. It is overwritten as that scan advances.
    Only URLs returned by the configured search provider are fetched here.
    """
    registry = tuple(platforms() if registry is None else registry)
    state = expansion_state if expansion_state is not None else {
        "email_wave2_queue": [], "email_wave3_queue": [], "evidence": []}
    seen_handles, seen_urls = set(), set()

    def enqueue(candidate, wave):
        handle = candidate.get("handle")
        if not isinstance(handle, str) or not handle or handle in seen_handles:
            return
        seen_handles.add(handle)
        entry = {
            "handle": handle,
            "source": candidate.get("source", "public_web_search"),
            "evidence_type": candidate.get("evidence_type", "public_page"),
            "evidence_url": candidate.get("evidence_url", ""),
            "queries_run": [],
            "queries_planned": handle_queries(handle, registry, deep=deep),
            "status": "queued",
            "known_links": candidate.get('known_links', []),
        }
        if not entry["queries_planned"]:
            entry.update(status="skipped_with_reason", reason="No compatible handle search in registry")
        if candidate.get('identifier_kind', 'handle') != 'handle':
            entry.update(status='skipped_with_reason', queries_planned=[],
                         reason='Platform-specific slug or numeric ID is not a reusable cross-site handle; direct URL retained')
        state[f"email_wave{wave}_queue"].append(entry)

    # Newly retrieved aliases get a turn before repeating the operator's seed.
    for candidate in sorted(candidates, key=lambda item: bool(item.get('provided_seed'))):
        enqueue(candidate, 2)
    if not allow_search:
        for entry in state["email_wave2_queue"]:
            entry.update(status="skipped_with_reason", reason="Handle expansion disabled for this evaluation variant")
    _save(checkpoint_path, redact(state))

    active_entry = None
    try:
        for wave in (2, 3):
            queue = state[f"email_wave{wave}_queue"]
            rounds = max((len(entry['queries_planned']) for entry in queue), default=0)
            # One platform search per handle per round. A single seed or alias
            # must not consume all ten searches before another handle gets one.
            work = ((entry, index) for index in range(rounds) for entry in queue
                    if index < len(entry['queries_planned']))
            for entry, index in work:
                if entry["status"] in ("skipped_with_reason", "budget_exhausted"):
                    continue
                active_entry = entry

                def record_query(query):
                    entry["queries_run"].append(query)
                    _save(checkpoint_path, redact(state))
                    if on_progress:on_progress()

                def record_evidence(row):
                    state["evidence"].append(dict(row, wave=wave, parent_handle=entry["handle"]))
                    if wave == 2:
                        for candidate in discovered_candidates([row]):
                            enqueue(candidate, 3)
                    _save(checkpoint_path, redact(state))

                rows = await search_queries(
                    [entry["queries_planned"][index]], providers, seen_urls=seen_urls,
                    on_query=record_query, subject=subject, on_row=record_evidence,
                    required_text=entry["handle"],
                    known_links=entry['known_links'], intent='handle',
                )
                exhausted = any(row.get("state") == "budget_exhausted" for row in rows)
                entry["status"] = "budget_exhausted" if exhausted else (
                    "searched" if index + 1 == len(entry['queries_planned']) else "queued")
                if exhausted:
                    entry['reason'] = providers.net.exhaustion_reason() or 'Request budget exhausted'
                _save(checkpoint_path, redact(state))
    except asyncio.CancelledError:
        reason = providers.net.exhaustion_reason() or "Scan interrupted before expansion finished"
        for pending_wave in (2, 3):
            for entry in state[f"email_wave{pending_wave}_queue"]:
                if entry["status"] != "queued":
                    continue
                entry.update(status="budget_exhausted", reason=reason)
                remaining = [q for q in entry["queries_planned"] if q not in entry["queries_run"]]
                for index, query in enumerate(remaining):
                    state["evidence"].append(dict(
                        type="email_search_budget_exhausted", method="public_web_search",
                        query=query, state="budget_exhausted", reason=reason,
                        fetched_at=now(), requested=None if entry is active_entry and index == 0 else False,
                        wave=pending_wave, parent_handle=entry["handle"],
                    ))
        _save(checkpoint_path, redact(state))
        raise
    return state
