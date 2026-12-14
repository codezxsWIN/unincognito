"""Historical breach observations from HIBP's documented account endpoint."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import date
from urllib.parse import quote

import httpx

from .model import now
from .platform_registry import platforms


def hibp_account_projector(body):
    """Retain validated breach metadata and discard unrelated response fields."""
    data = json.loads(body)
    if not isinstance(data, list):
        raise ValueError("Expected a breach array")
    breaches = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("Malformed breach record")
        for field in ("Name", "Title", "Domain", "BreachDate"):
            if not isinstance(item.get(field), str):
                raise ValueError("Malformed breach text field")
        if not item["Name"] or not item["Title"]:
            raise ValueError("Missing breach identity")
        date.fromisoformat(item["BreachDate"])
        if not isinstance(item.get("DataClasses"), list) or any(
            not isinstance(value, str) for value in item["DataClasses"]
        ):
            raise ValueError("Malformed breach data classes")
        breaches.append({
            key: item[key]
            for key in ("Name", "Title", "Domain", "BreachDate", "DataClasses")
        })
    return json.dumps({"breaches": breaches}, ensure_ascii=False, sort_keys=True)


def breach_evidence(breaches, fetched_at):
    """Project validated breach records into public evidence rows."""
    rows = []
    for breach in breaches:
        domain = breach["Domain"].lower().rstrip(".")
        platform = next(
            (item.name for item in platforms() if domain and item.accepts_host(domain)),
            None,
        )
        rows.append({
            "type": "hibp_breach",
            "method": "hibp",
            "site": domain,
            "platform": platform,
            "breach_date": breach["BreachDate"],
            "data_classes": breach["DataClasses"],
            "source_url": "https://haveibeenpwned.com/PwnedWebsites#"
                          + quote(breach["Name"], safe=""),
            "quote": f"Breach {breach['Title']} ({breach['BreachDate']}) exposed "
                     + ", ".join(breach["DataClasses"]),
            "fetched_at": fetched_at,
            "confidence": "medium",
        })
    return rows


async def check_hibp(email, api_key, session):
    """Fetch public breach metadata using an async HTTP session.

    The caller owns the session and supplies consent, request accounting, and
    persistence. Redirects are disabled to keep the API key on the HIBP host.
    """
    address = email.strip().lower()
    digest = hashlib.sha256(address.encode("utf-8")).hexdigest()
    key = api_key if api_key is not None else os.environ.get("HIBP_API_KEY", "")

    def outcome(kind, evidence, status=None):
        return [{
            "type": kind,
            "method": "hibp",
            "site": None,
            "evidence": evidence,
            "quote": evidence,
            "source_url": "https://haveibeenpwned.com/API/v3#AllBreachesForAnAccount",
            "fetched_at": now(),
            "email_sha256": digest,
            "http_status": status,
            "confidence": "unknown",
        }]

    if not key:
        return outcome("hibp_key_missing", "HIBP API key missing")
    url = "https://haveibeenpwned.com/api/v3/breachedaccount/" + quote(address, safe="")
    for attempt in range(4):
        try:
            response = await session.get(
                url,
                params={"truncateResponse": "false"},
                headers={"hibp-api-key": key, "user-agent": "unincognito-public-web"},
                follow_redirects=False,
            )
        except httpx.RequestError:
            return outcome("hibp_request_failed", "HIBP request failed")
        status = response.status_code
        if status == 429:
            if attempt == 3:
                return outcome("hibp_rate_limited", "HIBP returned 429 after 3 retries", status)
            try:
                delay = max(1.5, float(response.headers.get("retry-after", "1.5")))
            except ValueError:
                delay = 1.5
            await asyncio.sleep(delay)
            continue
        if status == 401:
            return outcome("hibp_key_invalid", "HIBP API key rejected", status)
        if status == 404:
            return outcome("hibp_not_in_breaches", "HIBP returned 404 for this email", status)
        if status != 200:
            return outcome("hibp_request_failed", f"HIBP returned HTTP {status}", status)
        try:
            breaches = json.loads(hibp_account_projector(response.text))["breaches"]
        except (TypeError, ValueError):
            return outcome("hibp_parse_failure", "Invalid HIBP breach metadata", status)
        if not breaches:
            return outcome("hibp_not_in_breaches", "HIBP returned an empty breach array", status)
        return [
            dict(row, email_sha256=digest, http_status=status)
            for row in breach_evidence(breaches, now())
        ]
