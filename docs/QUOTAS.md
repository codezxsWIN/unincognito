# Quotas and background scans

The default Free plan accepts 10 scans per UTC calendar month, allows one
running scan, and permits 1,000 outbound HTTP attempts. Pro accepts 500 scans,
allows five running scans, and permits 50,000 attempts. Configure the
`UNINCOGNITO_{FREE|PRO}_{SCANS|CONCURRENT|REQUESTS}` settings in the server
environment or private `.env`. These service limits are independent of Tavily
and HIBP subscription limits.

Admission checks the current tenant plan and reserves one scan atomically.
The eleventh Free submission returns HTTP 429, a specific error code, and
`Retry-After`. Accepted jobs beyond the concurrency limit remain in the database
queue. Workers claim jobs under the tenant row lock, so separate processes
cannot independently allocate the same slot. Tenant scheduling rotates fairly.

Every actual outbound HTTP attempt is charged immediately before dispatch,
including retries, redirects, failed connections and robots-file fetches.
Cache hits, offline reads and decisions that send no request are not charged.
When a request quota is exhausted mid-run, the transport stops dispatching;
coverage records the unattempted work as budget-exhausted. Queued jobs wait
for request capacity. Per-scan request budgets remain capped at 1,000.

Usage periods roll over at the UTC month boundary without deleting history.
Scans are charged when accepted; requests are charged in the month dispatched.
An accepted scan is not refunded after a failure or interruption. Plan changes
apply to subsequent admissions, request dispatches and concurrency claims.

## API workflow

Use an operator bearer token as described in `AUTHENTICATION.md`.

1. `POST /api/subjects` with a name, public `profile` or `email`, optional
   context, `confirm_consent: true`, and `adult: true`. The response contains
   the saved `subject_id`. A missing consent/adult attestation prevents intake.
2. Configure the tenant's Tavily key in Provider keys.
3. `POST /api/scans` with `{"subject_id":"...","options":{"budget":100,"anonymize":true}}`.
   The response is HTTP 202 with the queued job ID. An optional
   `Idempotency-Key` header makes retries reuse that job without charging twice;
   reusing the key for different inputs returns HTTP 409.
4. Poll `GET /api/scans/{id}` and retrieve its saved graph from
   `GET /api/investigations/{id}`. `GET /api/usage` shows usage, limits and queue
   counts. These routes are tenant-scoped.

The API permits 60 requests per minute per tenant by default. Authentication
submissions are also throttled, using keyed digests rather than stored raw IPs
or email addresses. Configure `UNINCOGNITO_API_PER_MINUTE` and
`UNINCOGNITO_AUTH_PER_MINUTE`. Password hashing/verification has a separate
two-operation concurrency bound.

Workers renew fenced leases. Expired/revoked workers cannot send new requests
or overwrite saved graphs. Changed or revoked consent invalidates the lease.
An expired job is marked interrupted with its saved observations retained;
it is never silently restarted. `UNINCOGNITO_LEASE_SECONDS` and
`UNINCOGNITO_WORKERS` control lease duration and the per-process worker pool.
