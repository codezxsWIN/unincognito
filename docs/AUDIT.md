# Audit records

The tenant administrator can read `/settings/audit`, or call `GET /api/audit`
with an operator bearer token. Results are newest first. `limit` accepts 1–500
events; pass the returned `next_cursor` as `before` for the next page. A cursor
from another tenant cannot select its records. Ordinary operators cannot read
the administrator log.

Scan admission, lease claim and terminal transition write `scan_queued`,
`scan_started` and `scan_completed` in the transaction that changes the job.
Idempotent submissions, repeated interruption and stale workers cannot create
duplicate lifecycle events. An expired worker records one interrupted completion
when its lease is reclaimed. Request counts in completion metadata come from
the job's charged HTTP attempts.

Successful login writes `login` in the session-creation transaction. Logout and
password reset also record their state changes. Decrypting each provider key
writes `key_read`; provider replacement/removal and master-key rewrapping write
`key_rotated`. Failed actions never create success records. If an audit insert
fails, the state change rolls back.

The JSON export endpoint rechecks current adult consent against the actual
investigation-to-subject foreign key, even when output IDs are anonymized. It
checks any saved consent digest, serializes the download and inserts
`export_downloaded` in one transaction. Revoked or replaced consent prevents
the download. The event records response preparation, not proof that the
client received every byte over the network.

Audit data contains generated event/operator IDs, hashed target references,
action, UTC timestamp and approved scalar metadata. `ip` stores an HMAC-SHA256
reference keyed by the server signing key; `user_agent` stores a browser family.
Raw IPs, forwarded headers, full user agents, subject names, email addresses,
queries, evidence text, provider values, passwords and authentication tokens are
excluded. Background jobs retain the sanitized initiating context so worker key
reads and scan completion remain attributable. Trusted CLI maintenance has no
HTTP context. Signing-key rotation changes future IP references.

The shared audit writer accepts `tenant_deleted`; tenant erasure must preserve
only a non-identifying deletion receipt while removing the tenant's owned log.
Audit records otherwise remain with their tenant until erasure. Application
administration does not treat audit timestamps as a tamper-proof ledger against
a database administrator.
