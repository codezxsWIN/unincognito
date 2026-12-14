# Operator authentication

The SaaS entry point is `python -m unincognito --data data/saas saas-serve`.
The older `serve` command is a loopback-only local workspace, not the SaaS
deployment entry point. Keep it out of the public reverse proxy.

Set `APP_ORIGIN` to the public HTTPS origin and `SESSION_SIGNING_KEY` to 32
random bytes encoded as base64. Generate the latter locally with
`python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"`
and store it in the server environment. Set `DATABASE_URL` for PostgreSQL;
otherwise the data directory contains `tenant-store.sqlite3`.

Sign up at `/signup`, open the verification link, confirm it, and sign in at
`/login`. Passwords use Argon2id with the library's recommended parameters and
are rehashed after login when parameters change. Verification/reset links expire
after an hour and are single-use. Resetting a password revokes all sessions and
outstanding reset links. Session cookies are signed, HttpOnly, Secure,
SameSite=Lax, host-only, and expire after twelve hours. Forms require CSRF tokens.
If delivery fails, `/resend-verification` issues a new link without creating a
second organization or exposing whether an address has an account.

Configure the existing `UNINCOGNITO_SMTP_*` settings for TLS email delivery. For
local development, `--dev-auth-links` prints verification/reset links to stdout
instead. This explicit development exception contains one-use credentials:
keep that console private. The flag is rejected outside development/test mode.
No subject mailbox is read. OAuth is an optional extension and is not enabled.

Use HTTPS even in development so browsers send Secure cookies. A TLS reverse
proxy can terminate HTTPS; direct local TLS also accepts `--tls-cert` and
`--tls-key`. In development only, the signing key is generated in the private
data directory when `--dev-auth-links` is supplied. Production requires the
environment key. Losing/changing the signing key invalidates existing links
and sessions. Access logging is disabled so action tokens in URLs are not logged.

JSON clients first fetch `/auth/csrf`, retaining its cookie, then submit that
token as `csrf` to the sign-up/login endpoints. A JSON login returns an access
token tied to the operator and tenant. Every `/api/*` route requires that token
in `Authorization: Bearer ...`; a session cookie alone does not authorize an API
request. Content queries derive their tenant from the authenticated operator;
platform-management routes separately check the platform role before managing
an explicitly named target. Web pages use the signed session cookie. Public
bootstrap/authentication pages, static assets, favicon and `/health` are
deliberate exceptions. Stripe's public webhook verifies its own signature.

The browser dashboard reads a session CSRF token from `/auth/session`, then
exchanges the cookie plus that token at `POST /auth/token`. Its bearer token
stays in JavaScript memory rather than local storage. A cookie alone still
cannot authorize `/api/*`. Native authentication forms reuse a valid form token
so another tab cannot invalidate an open form. Responses use `strict-origin`
referrer policy: paths and query tokens stay out of referrers while native HTTPS
form posts retain their Origin header. `Origin: null` and cross-origin submissions
remain rejected. See [MDN's Origin/referrer-policy behavior](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Referrer-Policy#effect_on_the_origin_header).

Password hashing reference: [argon2-cffi usage](https://argon2-cffi.readthedocs.io/en/stable/howto.html).
Cookie/session reference: [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
