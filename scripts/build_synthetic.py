"""Construct a labelled test world. Nothing here is a recorded real person.

The receipts deliberately use live endpoint schemas so all tests run through the
real parsers. Default empty/404 responses mean absent *in this synthetic world*.
This script is test-data construction, never a network discovery implementation.
"""
from pathlib import Path
import base64
import hashlib
import json
import sys
import tempfile
from urllib.parse import urlsplit
import msgpack
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from unincognito.engine import Engine
from unincognito.model import MECHANISMS
from unincognito.net import Response, Transport, search_url
from unincognito.providers import keybase_url
from unincognito.store import Store

ROOT = Path(__file__).resolve().parents[1]
STAMP = "2026-01-02T00:00:00+00:00"


def binding(username, github, version=2):
    private = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"unincognito SYNTHETIC TEST KEY, never use for identity").digest())
    kid = b"\x01\x20" + private.public_key().public_bytes_raw() + b"\x0a"
    payload = {"body": {"key": {"host": "keybase.io", "username": username, "kid": kid.hex()},
                         "service": {"name": "github", "username": github},
                         "type": "web_service_binding", "version": version},
               "ctime": 1767225600, "expire_in": 504576000, "seqno": 2, "prev": "ab" * 32}
    text = json.dumps(payload, separators=(",", ":"))
    signed = msgpack.packb([2, 2, bytes.fromhex(payload["prev"]), hashlib.sha256(text.encode()).digest(), 2, 1], use_bin_type=True) if version == 2 else text.encode()
    packet = {"body": {"detached": True, "hash_type": 10, "key": kid, "payload": signed,
                       "sig": private.sign(signed), "sig_type": 32}, "tag": 514, "version": 1}
    return {"sig": base64.b64encode(msgpack.packb(packet, use_bin_type=True)).decode(),
            "payload_json": text, "sig_status": 0, "rtime": None}, kid.hex()


def build():
    fixture = ROOT / "fixtures"
    fixture.mkdir(exist_ok=True)
    cache = fixture / "synthetic"
    net = Transport(cache, "offline")
    roster = [
        {"id": "chain", "name": "Mira Venkataraman", "context": {"college": "Helix College", "city": "Pune"}},
        {"id": "collision", "name": "Dev Shah", "context": {"city": "Jaipur"}},
        {"id": "sparse", "name": "Jun Park", "context": {"city": "Chennai"}},
        {"id": "blocked", "name": "Aria Chen", "context": {"college": "Delta College"}},
    ]
    truth = {"synthetic": True, "subjects": {
        "chain": {"accounts": ["https://github.com/mirav", "https://miralab.example.org", "https://github.com/obsidiankite",
                                  "https://gitlab.com/obsidiankite", "https://github.com/quietfern",
                                  "https://keybase.io/nimbuskey", "https://github.com/silversignal"]},
        "collision": {"accounts": ["https://github.com/devshah"], "expected_decline": True},
        "sparse": {"accounts": ["https://github.com/junpark", "https://gitlab.com/unlinkedj"], "expected_decline": True},
        "blocked": {"accounts": ["https://x.com/aria_chen"], "expected_decline": True},
    }}
    (fixture / "roster.json").write_text(json.dumps(roster, indent=2), encoding="utf-8")
    (fixture / "ground-truth.synthetic.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    (fixture / "SYNTHETIC-CONSENT.txt").write_text("SYNTHETIC TEST WORLD. No real subjects, accounts, consent signatures, or network recordings. Offline tests only.\n", encoding="utf-8")
    def put(url, body, status=200, mime="application/json"):
        if not isinstance(body, str):
            body = json.dumps(body, ensure_ascii=False)
        state = "ok" if status == 200 else "absent" if status == 404 else "blocked" if status == 403 else "unknown"
        net.put(Response(url, status, body, {"content-type": mime}, STAMP, state, "SYNTHETIC test-world response"))
    def results(query, urls):
        put(search_url(query), {"web": {"results": [{"url": u, "title": title, "description": snippet} for u, title, snippet in urls]}})
    for s in roster:
        urls = {"chain": ["https://github.com/mirav"], "collision": ["https://github.com/devshah", "https://github.com/devshah-other"],
                "sparse": ["https://github.com/junpark"], "blocked": ["https://x.com/aria_chen"]}[s["id"]]
        for hint in s["context"].values():
            results(f'"{s["name"]}" "{hint}"', [(u, s["name"], hint) for u in urls])
    def github(handle, name="Mira Venkataraman", bio="Helix College, Pune", **kwargs):
        put("https://api.github.com/users/" + handle,
            {"login": handle, "type": "User", "name": name, "bio": bio, "blog": "", "email": None, **kwargs})
    github("mirav", blog="https://miralab.example.org")
    github("obsidiankite")
    github("quietfern", email="mira@miralab.example.org")
    github("silversignal")
    results('"obsidiankite"', [("https://github.com/obsidiankite", "obsidiankite", "Mira Venkataraman"),
                              ("https://gitlab.com/obsidiankite", "obsidiankite", "Mira Venkataraman")])
    github("devshah", "Dev Shah", "Jaipur")
    github("devshah-other", "Dev Shah", "Jaipur; unrelated person in the synthetic ground truth")
    github("junpark", "Jun Park", "Chennai")
    put("https://x.com/aria_chen", "Public access forbidden in this synthetic scenario", 403, "text/plain")
    from unincognito.platform_registry import platforms
    put(next(platform for platform in platforms() if platform.id=='x').endpoint('aria_chen'),
        {'title':'Forbidden in this synthetic scenario'},403)
    put("https://miralab.example.org", '<html><head><title>Mira Venkataraman</title></head><body><p>Helix College · Pune</p><a rel="me" href="https://github.com/obsidiankite">My code</a></body></html>', mime="text/html")
    put("https://gitlab.com/api/v4/users?username=obsidiankite", [{"id": 41, "username": "obsidiankite", "name": "Mira Venkataraman", "bio": "Helix College, Pune", "web_url": "https://gitlab.com/obsidiankite"}])
    put("https://gitlab.com/api/v4/users/41", {"id": 41, "username": "obsidiankite", "name": "Mira Venkataraman", "bio": "Helix College, Pune", "web_url": "https://gitlab.com/obsidiankite"})
    from urllib.parse import urlencode
    commit_url = "https://api.github.com/search/commits?" + urlencode({"q": "author:mirav", "per_page": 100, "page": 1})
    put(commit_url, {"total_count": 1, "items": [{"author": {"login": "mirav"}, "commit": {"author": {"name": "Mira Venkataraman", "email": "mira@miralab.example.org"}}, "html_url": "https://github.com/mirav/lab/commit/" + "e" * 40}], "incomplete_results": False})
    results('"mira@miralab.example.org"', [("https://github.com/quietfern", "Mira Venkataraman", "mira@miralab.example.org")])
    signed, kid = binding("nimbuskey", "silversignal")
    sig_id, gist_id = "a" * 64 + "0f", "c" * 32
    user = {"basics": {"username": "nimbuskey"}, "profile": {"full_name": "Mira Venkataraman", "bio": "Helix College, Pune"},
            "public_keys": {"primary": {"kid": kid}}, "proofs_summary": {"all": [{"proof_type": 3, "nametag": "silversignal", "sig_id": sig_id,
            "human_url": f"https://gist.github.com/silversignal/{gist_id}"}]}}
    put(keybase_url("github", "mirav"), {"status": {"code": 0}, "them": [user]})
    put(keybase_url("usernames", "nimbuskey"), {"status": {"code": 0}, "them": [user]})
    put("https://keybase.io/_/api/1.0/sig/get.json?" + urlencode({"sig_id": sig_id}), {"status": {"code": 0}, "sigs": [signed]})
    put("https://api.github.com/gists/" + gist_id, {"owner": {"login": "silversignal"}, "files": {"proof.md": {"content": "Synthetic Keybase test proof\n" + signed["sig"], "truncated": False}}})
    # Enumerate every endpoint reachable under all variants. Supply explicit empty
    # search/profile answers for the finite synthetic world, then verify replay.
    with tempfile.TemporaryDirectory() as temp:
        store = Store(temp)
        for s in roster:
            store.enroll(s["id"], s["name"], s["context"], fixture / "SYNTHETIC-CONSENT.txt", True, "2026-01-01T00:00:00Z", True)
        for iteration in range(8):
            missing = set()
            for s in roster:
                for disabled in [(), MECHANISMS, *((m,) for m in MECHANISMS)]:
                    run = Engine(store, s["id"], cache, "offline", disabled=disabled).run()
                    missing.update(e["url"] for e in run["events"] if "Offline receipt missing" in e["note"])
            if not missing:
                break
            for url in sorted(missing):
                if "api.search.brave.com/" in url:
                    put(url, {"web": {"results": []}})
                elif "/user/lookup.json" in url:
                    put(url, {"status": {"code": 0}, "them": []})
                elif "/search/commits?" in url or "/search/users?" in url:
                    put(url, {"total_count": 0, "items": [], "incomplete_results": False})
                elif "gitlab.com/api/v4/users?" in url:
                    put(url, [])
                elif urlsplit(url).hostname=='api.twitch.tv' and urlsplit(url).path=='/helix/users':
                    put(url, {'data':[]})
                elif urlsplit(url).hostname=='gql-beta.hashnode.com':
                    put(url, {'data':{'user':None}})
                else:
                    put(url, {"message": "Absent in the synthetic test world"}, 404)
        else:
            raise RuntimeError("Synthetic world did not converge to complete replay")
    print(f"Built synthetic fixtures: {len(list(cache.glob('*.json')))} response receipts. No live network used.")


if __name__ == "__main__":
    build()
