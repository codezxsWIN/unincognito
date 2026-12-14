# Deploy unincognito

Use a host with Docker Engine and Compose 2.24.4+ (Docker Desktop works for local
development), a public hostname for production, and a TLS SMTP relay for public
signup/reset email. Python 3.11+ runs the local configuration generator. No Redis
is required: PostgreSQL holds the fenced job queue and monthly quota counters.

For a fresh checkout, generate independent keys without printing them:

```sh
python scripts/init_deploy.py --domain audit.example.org
```

This exclusively creates `.env` with restrictive POSIX permissions. It refuses
to overwrite an existing file. If you already have a CLI `.env`, use `--out
deploy/.env` and add `--env-file deploy/.env` to Compose commands. Back up the
master encryption key and session signing key separately before proceeding.
The generated PostgreSQL passwords are URL-safe hexadecimal; preserve that format.

Edit the private file to configure `UNINCOGNITO_SMTP_HOST`, `..._FROM`, `..._TLS`
(`ssl` or `starttls`), `..._PORT`, and optional `..._USERNAME`/`..._PASSWORD`.
Point the hostname's DNS to the server and allow inbound TCP 80/443, optionally
UDP 443. `APP_DOMAIN` and `APP_ORIGIN` must describe the same HTTPS site.

```sh
docker compose up -d --build
docker compose ps
```

Caddy obtains/renews TLS certificates. Only the proxy publishes ports; the app
and PostgreSQL stay on the internal network. The app runs as UID10001 with a
read-only image filesystem and a private writable data volume. PostgreSQL has
separate administration and non-superuser application roles. Initial creation
of that role runs only on a new database volume. Changing a password in `.env`
does not change an existing database password; use the rotation procedure.

Schema creation/migration runs at startup under a PostgreSQL advisory lock and is
idempotent. Imported explicit tenant IDs advance the PostgreSQL sequence before
new signups. Do not scale app replicas without shared tenant receipt storage.
`docker compose down` preserves data; never add `--volumes` to ordinary restarts.

Open the HTTPS site, sign up, follow the verification link, sign in, and save a
Tavily key in **Provider keys**. HIBP is optional. Each tenant supplies its own
encrypted keys; the server does not fall back to a global Tavily/HIBP key. Add an
adult subject's consent and seed in **New investigation**. The graph, evidence,
coverage, JSON and filtered CSV exports are available from the saved investigation.
`BILLING_DISABLED=true` runs without Stripe. Enabling billing requires your own
Stripe secret, webhook secret and fixed recurring Pro Price; see [BILLING.md](BILLING.md).

For an isolated local demonstration without SMTP:

```sh
python scripts/init_deploy.py --out deploy/.env
docker compose --env-file deploy/.env -p unincognito-local -f docker-compose.yml -f deploy/compose.local.yml up -d --build
```

Open `https://localhost:9443`. The explicit development override prints one-use
auth links to local app logs; never use it on a public host or share those logs.
Local Caddy uses its own CA. A test client can verify with its exported CA file;
installing local browser trust is an operator decision. No TLS verification is
disabled by the smoke script. The local HTTP port is 9080; use the HTTPS URL
directly because automatic redirects assume the standard external HTTPS port.

`/health` is process liveness. `/ready` returns HTTP200 only when the database,
configured key vault/auth delivery and enabled maintenance/scan threads are
available; it returns503 with component booleans otherwise. Mail configuration
readiness does not prove successful delivery. Monitor these HTTP status codes
and the structured `unincognito.http`, worker and erasure events. Logs omit query
strings, request bodies, headers, exception messages and third-party tracebacks.
Proxy access logs stay off; its HTTP error-request logger is excluded to avoid
logging one-use tokens during an upstream outage. Monitor HTTP failure status codes.
Client IP audit/throttling currently sees the direct gateway address; forwarded
headers are deliberately not trusted. Enforce client-specific limits at the proxy.

For reproducible local validation after `up`, put a CLI Tavily key in the launch
environment or ignored root `.env`, then run `scripts/compose_smoke.py --help`.
The script signs up a development operator, saves the key through tenant settings,
runs the consented email seed via the queue, verifies TLS with Caddy's local CA,
exports anonymized JSON/CSV and revokes the session. It never reads a private mailbox.
See [RUNBOOK.md](RUNBOOK.md), [BACKUP.md](BACKUP.md) and [SECURITY.md](SECURITY.md)
for operational procedures and boundaries.

References: [Compose readiness ordering](https://docs.docker.com/compose/how-tos/startup-order/),
[Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy),
[PostgreSQL image](https://hub.docker.com/_/postgres/).
