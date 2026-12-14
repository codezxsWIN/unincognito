"""Read non-person endpoints to check real HTTP connectivity and error contracts.

This does not scan a human, enroll a subject, or establish live identity accuracy.
It records endpoint responses separately from synthetic test-world fixtures.
"""
from pathlib import Path
import json
from unincognito.net import Transport

ROOT = Path(__file__).resolve().parents[1]
net = Transport(ROOT / "fixtures" / "contracts", mode="live", budget=12, ttl=0)
checks = [
    ("GitHub metadata", "https://api.github.com/meta"),
    ("GitHub invalid account syntax", "https://api.github.com/users/invalid_account_syntax!"),
    ("GitLab invalid username query", "https://gitlab.com/api/v4/users?username=%21unincognito_contract_probe%21"),
    ("Keybase invalid account syntax", "https://keybase.io/_/api/1.0/user/lookup.json?usernames=invalid%21&fields=basics"),
    ("RDAP reserved invalid TLD", "https://rdap.org/domain/unincognito-contract-check.invalid"),
]
results = []
for name, url in checks:
    r = net.get(url, api=True)
    results.append({"check": name, "url": url, "status": r.status, "state": r.state,
                    "body_hash": r.body_hash, "fetched_at": r.fetched_at, "note": r.note})
document = {"real_network": True, "contains_human_subjects": False,
            "description": "Infrastructure/error contracts only; not a real-person discovery evaluation", "checks": results}
(ROOT / "docs" / "ENDPOINT-CHECKS.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
print(json.dumps(document, indent=2))
