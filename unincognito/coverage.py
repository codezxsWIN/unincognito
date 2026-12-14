"""Coverage for attempted requests and explicitly unattempted work."""
from collections import Counter


OUTCOMES = (
    "fetched_with_content", "fetched_no_content", "not_found", "blocked_by_robots",
    "auth_required", "rate_limited", "empty_response", "parse_failure",
    "budget_exhausted", "skipped_with_reason",
)


def classify(row):
    status = row.get("http_status", row.get("status", 0))
    state = row.get("state", "")
    reason = str(row.get("reason", row.get("note", ""))).lower()
    kind = row.get("type", "")
    if state in ("budget_exhausted", "deadline_exhausted") or "budget exhausted" in reason or 'quota exhausted' in reason:
        return "budget_exhausted"
    if "robots.txt disallows" in reason:
        return "blocked_by_robots"
    if status == 401 or state == "auth_required" or kind in ("hibp_key_missing", "hibp_key_invalid"):
        return "auth_required"
    if status == 429 or state == "rate_limited" or kind.endswith("_rate_limited"):
        return "rate_limited"
    if state in ("malformed", "parse_failure") or kind.endswith("_parse_failure"):
        return "parse_failure"
    if state == "empty_response":
        return "empty_response"
    if status in (404, 410):
        return "not_found"
    if status == 200 and state in ("no_results", "no_literal_email", "no_match"):
        return "fetched_no_content"
    if status == 200 and (state == "ok" or kind in ("gravatar_profile", "hibp_breach")):
        return "fetched_with_content"
    return "skipped_with_reason"


def coverage_matrix(rows, events):
    """One cell per operation outcome, with auxiliary transport operations."""
    cells = []
    represented = set()
    for row in rows:
        if row.get("type") in ("namesake_check", "public_contact", "profile_published_link"):
            continue
        url = row.get("source_url", row.get("page_url", ""))
        stamp = row.get("fetched_at", "")
        if url:
            represented.add((url, stamp))
        cells.append(dict(
            kind=row.get("type", "operation"), result=classify(row),
            url=url, http_status=row.get("http_status", 0), fetched_at=stamp,
            reason=row.get("reason", row.get("evidence", row.get("state", ""))),
            query=row.get("query", ""), handle=row.get("parent_handle", ""),
            requested=row.get("requested", bool(row.get("http_status"))),
        ))
    for event in events:
        if (event["url"], event["fetched_at"]) in represented:
            continue
        cells.append(dict(
            kind="transport", result=classify(event), url=event["url"],
            http_status=event["status"], fetched_at=event["fetched_at"],
            reason=event.get("note", ""), requested=bool(event["status"]) and not event.get("cached"),
            cache_hit=bool(event.get("cached")),
        ))
    return cells


def coverage_summary(cells, requests):
    counts = Counter(row["result"] for row in cells)
    total = len(cells)
    return dict(
        denominator=total,
        denominator_description="Recorded operation outcomes, including explicitly skipped work",
        wire_requests=requests,
        counts={outcome: counts[outcome] for outcome in OUTCOMES},
        percentages={outcome: round(100 * counts[outcome] / total, 2) if total else 0
                     for outcome in OUTCOMES},
    )
