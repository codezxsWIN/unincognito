# Audit a mailbox you own

You can use profile searches and deep dives without configuring email delivery.
The optional email audit requires a code sent to your mailbox and entered in the
application. A successful SMTP submission does not unlock lookups by itself.

## Configure delivery locally

Set these variables in the PowerShell session where you start unincognito. Use
your mail provider's documented SMTP host and a sender you control:

```powershell
$env:UNINCOGNITO_SMTP_HOST = 'YOUR_SMTP_HOST'
$env:UNINCOGNITO_SMTP_FROM = 'YOUR_SENDER_ADDRESS'
$env:UNINCOGNITO_SMTP_TLS = 'ssl'
$env:UNINCOGNITO_SMTP_PORT = '465'
$env:UNINCOGNITO_SMTP_USERNAME = 'YOUR_SMTP_USERNAME'
$smtpSecret = Read-Host 'SMTP password or app password' -AsSecureString
$env:UNINCOGNITO_SMTP_PASSWORD = [System.Net.NetworkCredential]::new('', $smtpSecret).Password
.\.venv\Scripts\python.exe -m unincognito email-readiness
```

For STARTTLS use `starttls` and your provider's port (usually 587). Plaintext SMTP
is refused. A trusted TLS relay can omit both username and password. Settings
readiness checks syntax only; it does not prove delivery. Do not put passwords
in source files or send them in chat. Close the shell to clear its process-local
environment. Restart the server from this configured shell to use these settings.
For Gmail, follow [Google's SMTP instructions](https://support.google.com/mail/answer/7104828)
and complete account authentication yourself.

## Verify in the dashboard

Select your own saved adult identity and open **Verify an email address you own**.
Enter your mailbox, confirm that you own it, and request a code. Enter the eight
digits from the email. The challenge expires after ten minutes, allows five
attempts, and cannot be reused. Resends are limited to once per minute and five
requests per hour across a subject or recipient. Codes are stored as salted
scrypt hashes. The verified grant expires after 30 days and is invalidated by
consent changes or revocation. Synthetic identities cannot send verification mail.

If SMTP is not configured, the panel reports the missing settings. Continue with
profile searches; there is no email verification bypass.

After entering the delivered code, use **Mailbox source audit** in the same
panel. Select a verified mailbox and press **Run mailbox source audit**. An audit
runs in a background thread; completed channels appear while others are still
running. Each row shows site, channel, quotation, confidence/limits, observation
time and a source link. Use **Source channel** to filter, then **Export filtered
rows as CSV** to download that selection. Quotes are rendered as text, and CSV
formula cells are neutralized. An empty table is not a claim of account absence:
read each channel's status above the table.

Saved audits are separate from profile graphs. Select one under **Saved mailbox
audits** to reopen it, or refresh the list after reconnecting. Restarting the
server marks unfinished audits interrupted; starting a new audit makes a fresh
bounded job. Results and CSV downloads require current consent and a current
verification grant for that exact mailbox. Changing the selected identity clears
the displayed results. Only one profile or mailbox investigation runs at a time.

For optional RDAP matching, enter up to five domains you own and tick the domain
ownership box. The app never assumes that a mailbox-provider domain belongs to
you. Without supplied domains, this channel is explicitly not requested.

## Verify and audit from PowerShell

Use the same private `--data` directory and your subject ID throughout:

```powershell
.\.venv\Scripts\python.exe -m unincognito --data data email-code --subject SELF_ID --email 'YOUR_EMAIL' --confirm-own-email
.\.venv\Scripts\python.exe -m unincognito --data data verify-email --subject SELF_ID --challenge CHALLENGE_ID
.\.venv\Scripts\python.exe -m unincognito --data data verified-emails --subject SELF_ID
.\.venv\Scripts\python.exe -m unincognito --data data email-audit --subject SELF_ID --email 'YOUR_EMAIL' --out data/email-audit.json
```

The verification command prompts privately for the code. `--code-stdin` supports
local automation; no command-line code argument is accepted. The audit refuses
an unverified mailbox before creating its response cache. Requests, retries and
cache replays recheck ownership and active consent. An offline audit uses
`--mode offline` and the same cache; it still requires a current mailbox grant.
For owned-domain RDAP, append `--domain 'YOUR_DOMAIN' --confirm-own-domains`;
repeat `--domain` for additional owned domains. The dashboard exposes live mode;
offline replay is available through the CLI.

## Configure and interpret sources

**HIBP:** set `HIBP_API_KEY` locally using a hidden prompt as for the SMTP secret.
The email k-anonymity endpoint requires an eligible Pro or High RPM subscription;
see [HIBP's API documentation](https://haveibeenpwned.com/API/v3).
Only the first six SHA-1 characters of the normalized email go to the range API.
The matching suffix and breach names are retained; unrelated range records are
discarded before response bodies are hashed or saved. Receipts explicitly identify
this filtered projection rather than claiming to preserve the full wire response.
Different mailboxes sharing a prefix have separate cache partitions.

Missing or rejected keys, throttling and malformed responses produce incomplete
channel outcomes, never a claim that an account is absent. There is no direct-email
or password-breach fallback. A valid range with no matching suffix means no match
in that source's covered data, which excludes sensitive and retired breaches.

A breach row reports historical dataset exposure. It does not prove current
registration. Breach catalogue verification and spam-list classification are not
yet joined, so do not interpret these rows as proof that you created an account.

**Gravatar:** the [public profile API](https://docs.gravatar.com/sdk/profiles/)
accepts the SHA-256 of the normalized email. The response must contain that exact
hash and a Gravatar profile URL. Published linked accounts are retained as links
from one source family, deduplicated by URL. Their destinations are not fetched by
this command. A 404 means no profile for this primary-email hash, not proof that
the mailbox has never been used on Gravatar or another service. The observed
HTTP 404 `Profile not found` response is recorded as a public-profile `no_match`;
unrecognized/disabled-profile errors remain unresolved. The parser also checks
the requested and resolved hash-endpoint URLs. Its recorded public-canary
replay does not create a mailbox verification grant.

The JSON contains channel outcomes, per-site rows, source URLs, exact field
quotes, timestamps, response hashes and request events. Confidence descriptions
state what was observed; they are not calibrated identity probabilities.

**PGP keyserver:** queries the machine-readable index at keys.openpgp.org for the
verified mailbox. It retains exact matching UID lines, real-name fields and
other emails published in those UIDs; related emails are not queried. Revoked,
disabled and expired flags are retained. Key signatures are not independently
verified. Email queries use a persistent 60-second host cooldown. An exact
`No key found for email address ...` response to the bound mailbox lookup is
reported as `no_match` for this keyserver at that time. Generic 404/410 pages
remain `unknown`; access failures and throttling retain their error states.
Neither outcome establishes that no key exists elsewhere or that the mailbox
has no registered accounts. See the [keyserver API](https://keys.openpgp.org/about/api/).

The shipped `fixtures/recorded-email/keyserver-no-result.json` contains a real
negative public lookup and its body hash. Its offline test exercises cache
persistence and the production parser. Positive UID extraction is covered by
synthetic tests; this negative fixture does not prove a positive lookup or a
delivered-code mailbox audit. The public protocol canary never receives an
ownership grant and is not added to an identity graph.

**Public commits:** searches GitHub commit author-email metadata and retains at
most 20 exact-mailbox matches, with published commit, repository and account
URLs. A search account link is retained only when it binds to the returned
account login. Commit author fields are self-reported and spoofable; they do not
prove account ownership. Pagination and incomplete search coverage remain
explicit. See [GitHub commit search](https://docs.github.com/en/search-github/searching-on-github/searching-commits).

**Public mentions and mailing archives:** use the configured search provider,
then fetch candidate public pages. A search snippet alone never creates an
evidence row: the fetched page must contain the literal mailbox in visible text
or a mailto field. Archive queries target lore.kernel.org, public Google Groups
and mailing-list pages. Missing search keys, inaccessible pages and stale results
remain unresolved. A visible email does not establish the identity of a sender.

**WHOIS/RDAP:** queries explicitly supplied owned domains through RDAP bootstrap
and retains only contact email fields matching the verified mailbox. Other
contact names, street addresses, phone numbers and email addresses are discarded
before receipt persistence. The saved hash covers that filtered projection,
not the full wire response. Registrar or technical roles do not prove registrant
ownership. Redacted records and missing matches remain inconclusive.

## Current limits and verification

Seven public-source channels and a separately opt-in oracle channel are connected.
The oracle has one adapter, Mozilla account status, against the requested twenty.
It does not send forgot-password requests or trigger third-party mail. The
twenty-site forgot-password-flow requirement remains incomplete. No twenty-site
registration-coverage claim is made.
Ordinary graph email pivots stay disabled rather than bypassing mailbox checks.

## Optional Mozilla account-status check

After entering the delivered mailbox code, enable **Optional account-status
oracle**, select **Mozilla account status**, and acknowledge the displayed data
transmission warning. Changing the selected identity resets these options;
changing the mailbox resets the warning acknowledgement. All three choices are
also enforced by the backend before any oracle cache or transport is created.

CLI equivalent, using your own previously verified mailbox:

```powershell
.\.venv\Scripts\python.exe -m unincognito --data data email-audit --subject SELF_ID --email 'YOUR_EMAIL' --oracle-enabled --oracle-site mozilla --acknowledge-oracle-warning --out data/email-audit.json
```

The adapter sends a POST containing only the verified email to
`https://api.accounts.firefox.com/v1/account/status`. Mozilla documents this as
an account-status endpoint that keeps the email out of URL query parameters.
It is not the login, account-create or password-reset endpoint. See
[Mozilla's API](https://mozilla.github.io/ecosystem-platform/api).

The response must contain a boolean `exists`; numbers, strings, missing fields,
HTML and access errors cannot establish existence. The stored response is an
explicit projection containing only that boolean. Other response fields,
cookies and the plaintext request-email body are not persisted. A true signal
does not prove who created or controls an account. A false signal is limited to
this endpoint at the recorded time. Neither is an identity probability.

The request has a five-second deadline, one attempt, and no followed redirects.
An atomic SQLite reservation limits this endpoint to one request per second
across processes sharing this oracle cache. Provider throttling is retained;
cached replay makes no new request. Microsoft and Auth0 are code-owned exclusions
with documented lockout policies, not configurable probe destinations. Unknown
site IDs are refused as unsupported. Other nineteen site adapters remain absent.

The endpoint contract and production transport are connected, but acceptance is
currently synthetic: captured test OTP, synthetic account-status responses,
real cache/persistence paths and localhost API tests. No real Mozilla lookup,
real mailbox delivery or recorded oracle response fixture is claimed.

Tests capture synthetic SMTP delivery and synthetic provider responses, including
real local HTTP endpoint tests. They do not prove actual mailbox delivery or a
live verified-email scan. SMTP setup was deferred by the operator, and no live
email-audit result is claimed for this build.

The separate public-protocol check made four real HTTP attempts: a keyserver 404,
a GitHub search response parsed into three matching commit observations, and an
RDAP redirect plus a response with no matching mailbox. It created no identity
graph or verification grant. One privacy-filtered RDAP fixture is shipped under
`fixtures/recorded-email`; positive PGP UID parsing and the other new channels
still lack recorded positive-response fixtures. Synthetic parser tests do not
fulfil that live acceptance requirement.
