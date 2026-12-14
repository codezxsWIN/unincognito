"""Decisions based on published context fields, with explicit missing data."""
from __future__ import annotations

import json
import re

from .model import now


def _words(value):
    return re.findall(r"[^\W_]+", value.casefold(), re.UNICODE)


def context_mismatches(values, context):
    conflicts = []
    for subject_field, profile_field in (
        ("city", "location"), ("employer", "company"), ("college", "college")
    ):
        expected, observed = context.get(subject_field), values.get(profile_field)
        if not isinstance(expected, str) or not isinstance(observed, str):
            continue
        wanted, found = set(_words(expected)), set(_words(observed))
        if wanted and found and not (wanted <= found or found <= wanted):
            conflicts.append(dict(subject_field=subject_field, profile_field=profile_field,
                                  expected=expected, observed=observed))
    return conflicts


def check_namesake(values, subject, *, source_url, source_hash, fetched_at=None):
    """A context match permits expansion while identity remains unverified."""
    context = subject.get("context", {})
    tokens = {
        token for key, value in context.items()
        if key in ("occupation", "city", "college", "employer", "graduation_year", "age_band")
        and isinstance(value, str)
        for token in _words(value) if len(token) >= 3 or token.isdigit()
    }
    matched = sorted({
        token for key, value in values.items() if key != "name" and isinstance(value, str)
        for token in _words(value) if token in tokens
    })
    expected_name = set(_words(subject.get("name", "")))
    observed_name = set(_words(values.get("name") or ""))
    name_match = bool(expected_name and expected_name <= observed_name)
    conflicts = context_mismatches(values, context)
    conflict_fields = {item["subject_field"] for item in conflicts}
    decision = (
        "excluded" if {"city", "employer"} <= conflict_fields
        else "confirmed_by_context" if matched else "possible_namesake"
    )
    stamp = fetched_at or now()
    return dict(type="namesake_check", method="published_context",
                fields_checked=list(values), fields_values=values,
                fields_missing=[key for key, value in values.items() if not value],
                tokens_found=matched, tokens_conflicting=conflicts,
                context_mismatches=conflicts, name_match=name_match,
                decision=decision, at=stamp, fetched_at=stamp,
                source_url=source_url, source_hash=source_hash,
                quote=json.dumps(values, ensure_ascii=False),
                confidence="unknown", identity_probability=None)


def html_profile_fields(body, url):
    from .providers import ProfileHTML
    parser = ProfileHTML(url)
    parser.feed(body)
    values = dict(name=None, bio=None, company=None, location=None, blog=None, college=None)
    values.update(parser.profile_fields)
    values["name"] = values["name"] or next(iter(parser.names), None)
    values["bio"] = values["bio"] or parser.description or None
    return values
