# Security boundaries

Unincognito supports consenting-adult public-web investigations. Seeds, search
results and nearby handles are unverified observations. It does not enumerate
password-reset endpoints, use broker APIs, read private mailboxes, or maintain a
global email-to-identity index. HIBP describes historical breach exposure; a
Gravatar profile describes a public profile. Neither proves current registration
elsewhere. Operator confirmation is kept separate from machine evidence.

## Isolation and authorization

Every content read/write uses a tenant repository; raw and unscoped tenant SQL,
cross-tenant inserts, ownership changes and unsupported joins are rejected.
Composite tenant/parent foreign keys protect child records. PostgreSQL tenant-row
locks serialize quota admission, worker claims, snapshots and erasure; fenced,
consent-bound leases prevent stale workers from saving results. Scoped SQLite is
the local alternative. The provided PostgreSQL application role has no superuser,
database-creation or role-creation privileges. Database/server administrators can
still access tenant data: this is not an isolation boundary against the host owner.

Passwords use Argon2id. Operators verify their email using a one-use, expiring link;
sessions are signed, time-limited and server-revocable. Host-only cookies are
Secure/HttpOnly/SameSite=Lax. Browser writes require CSRF tokens and exact-origin
checks. APIs require a tenant-bound bearer token; the UI holds it only in memory.
Reset, logout, suspension and deletion revoke sessions. Public signup never grants
platform administration. Trusted local provisioning is an explicit server-admin
operation. TLS SMTP is required outside the explicit local dev-link fallback.

## Keys, billing and request boundaries

Each tenant receives a random 256-bit data-encryption key. AES-GCM envelopes wrap
it with a 32-byte master secret and bind provider ciphertext to the tenant/provider
using AAD and fresh nonces. Settings expose only configuration state and last 4.
Provider-key reads/changes are audited atomically. Immutable per-scan credential
snapshots prevent another tenant or process-global key from replacing them.
Known credential values are redacted at receipt/result/error boundaries;
credential-bearing URLs are refused. Encrypt the underlying disks and backups:
the application encrypts provider credentials, not every subject or public HTML body.

The engine checks public URLs, ports and redirects and connects sockets to validated
public DNS answers, retaining the original Host/TLS name. Private, loopback,
metadata, mixed public/private DNS responses and local sockets are refused. This
also closes the DNS check/connect race. Robots restrictions remain visible as
restrictions. HTTP time/body/redirect/retry limits, per-domain pacing, tenant
request budgets, monthly quotas and API/auth throttles bound work. Internal
methods are trusted code interfaces, not a generic public URL-fetch endpoint.

Stripe uses its official SDK, a fixed server Price and validated hosted URLs.
Webhook signatures, API version and test/live mode are checked; subscriptions are
re-fetched under the tenant lock before granting quotas. Caller metadata and the
Checkout return page never grant entitlement. Cancellation is checked before
erasure. Stripe customer initialization has a persistent random retry identity
that cannot be inherited through a recycled tenant number. No card details or raw
webhook payloads are persisted. Real payment validation requires operator setup;
mock SDK/event checks do not establish a completed real charge.

## Evidence, exports and logs

Saved observations include quotes, source URLs, timestamps, hashes, classifications
and confidence arithmetic. Duplicated source families do not become independent
confirmation. Namesakes with missing context remain visible without expansion;
context mismatches require recorded fields. Empty/blocked/rate-limited work is
reported in coverage rather than relabeled absent. Export authorization rechecks
the actual persisted subject and current consent; JSON/CSV are tenant-scoped and
audited. Spreadsheet-shaped CSV cells are escaped to prevent formula execution.

`--anonymize` masks identifiers in exported investigations and marks altered
quotes. A body hash continues to describe its recorded body, not the masked quote.
Private integrity receipts can retain fetched public bodies and query metadata;
an anonymized export is not a claim that the underlying evidence store contains
no personal data. Access and retention controls must cover that store and backups.

Audit events store opaque actor/target references, an IP HMAC, coarse browser family
and allowlisted metadata. Application logs allowlist route templates/status/timing
and exception classes; they omit bodies, headers, query strings, arbitrary exception
messages and tracebacks. Caddy access logging stays off and its HTTP error-request
logger is excluded because upstream failures can otherwise log token-bearing URIs.
Monitor proxy HTTP status codes instead. The explicit local dev
auth-link fallback is an exception for authentication testing: keep those logs
private and never expose that override publicly. Forwarded client-IP headers are
not trusted; add client-specific throttling at the gateway if required.

## Erasure, recovery and limits

Deletion first disables the workspace and revokes its jobs/sessions, then purges
managed files and every owned table after 30 days or immediately on confirmed
request. Receipt writes and directory creation hold the same tenant fence, so an
in-flight response cannot resurrect data. Failed cleanup remains disabled for
retry. The surviving deletion receipt contains only action/time/mode/random ID;
cross-tenant audit targets/context are scrubbed. External backups/exports and
vendor financial records require separate retention handling. See
[TENANT-ERASURE.md](TENANT-ERASURE.md) and [BACKUP.md](BACKUP.md).

Host compromise, stolen browser sessions, malicious insiders with server/database
administration, provider misbehavior and an operator's false consent assertion
are outside the application isolation guarantee. Search recall and provider access
are limited; an empty result is not proof of no footprint. Public-web content can
change between runs. Keep dependencies/images current and repeat the focused
isolation, network and restore checks after relevant updates. Report a suspected
security defect privately to the deployment operator with redacted reproduction
steps; never include raw API keys, session tokens or mailbox data.
