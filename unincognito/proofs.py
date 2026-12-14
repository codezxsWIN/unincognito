"""Verify supported Keybase device signatures locally, fail closed on other formats.

The active KID list is trusted from Keybase's HTTPS lookup response. This is not
a replacement for the official client's complete Merkle/sigchain verification.
"""
from __future__ import annotations
import base64
import hashlib
import json
import time
import msgpack
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def active_kids(public_keys):
    found = set()
    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get("kid"), str):
                found.add(value["kid"].lower())
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(public_keys)
    return found


def verify_binding(entry, username, service, handle, trusted_kids, current_time=None):
    """Return signed JSON only after signature, inner/outer, name and age checks."""
    current_time = time.time() if current_time is None else current_time
    if entry.get("rtime") or entry.get("sig_status", 0) != 0:
        raise ValueError("Revoked or inactive proof")
    try:
        packet = msgpack.unpackb(base64.b64decode(entry["sig"], validate=True), raw=False)
        b = packet["body"]
        kid = b["key"]
        if not (packet["tag"] == 514 and packet["version"] == 1 and b["sig_type"] == 32
                and b["hash_type"] == 10 and b["detached"] is True
                and len(kid) == 35 and kid[:2] == b"\x01\x20" and kid[-1:] == b"\x0a"):
            raise ValueError("Unsupported signature packet")
        if kid.hex() not in trusted_kids:
            raise ValueError("Signing key is not in the active Keybase lookup")
        Ed25519PublicKey.from_public_bytes(kid[2:-1]).verify(b["sig"], b["payload"])
        payload_json = entry["payload_json"]
        inner = json.loads(payload_json)
        if inner["body"].get("version") == 2:
            outer = msgpack.unpackb(b["payload"], raw=False)
            if not (len(outer) in (5, 6, 7) and outer[0] == 2 and outer[1] == inner["seqno"]
                    and outer[3] == hashlib.sha256(payload_json.encode()).digest()
                    and outer[4] in (2, 9) and (len(outer) < 6 or outer[5] == 1)):
                raise ValueError("Outer signature does not bind this service payload")
            previous = bytes.fromhex(inner["prev"]) if inner.get("prev") else None
            if outer[2] != previous:
                raise ValueError("Outer and inner previous-link hashes differ")
        elif b["payload"] != payload_json.encode():
            raise ValueError("Signature does not bind the provided JSON")
        key = inner["body"]["key"]
        binding = inner["body"]["service"]
        if key["host"] != "keybase.io" or key["username"].lower() != username.lower() or key["kid"] != kid.hex():
            raise ValueError("Proof signer identity mismatch")
        if inner["body"]["type"] not in ("web_service_binding", "web_service_binding_with_revoke"):
            raise ValueError("Not a service-binding proof")
        if binding["name"] != service or binding["username"].lower() != handle.lower():
            raise ValueError("Service or account mismatch")
        if inner["ctime"] > current_time + 300 or inner["ctime"] + inner["expire_in"] <= current_time:
            raise ValueError("Expired or future-dated proof")
        return payload_json
    except (KeyError, TypeError, InvalidSignature, msgpack.UnpackException) as exc:
        raise ValueError(f"Invalid or unsupported proof: {type(exc).__name__}") from exc
