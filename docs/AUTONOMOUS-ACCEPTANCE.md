# Live acceptance ledger

This ledger distinguishes a real HTTP request from a cache replay, a robots
check from a profile request, and an account's existence from its human owner.

## Current native-adapter check

The latest 55-entry check is [CURRENT-POSITIVE-CHECK.json](CURRENT-POSITIVE-CHECK.json):
22 PASS, one FAIL and 32 access/authentication/identifier restrictions. SoundCloud,
Wattpad and Mastodon passed their dedicated parsers. Twitch uses its native API
and refuses locally without both credentials; the earlier HTML acceptance is
not current API acceptance. Bandcamp's authorized canary artist URLs redirected
to signup. Wattpad passed this check after the earlier robots restriction.
Earlier counts below describe historical runs, not the current check.
There are 29 dedicated HTTP adapter functions, 25 shared HTML entries and generic
WHOIS JSON. No registered adapter delegates to the generic federated method.
Mastodon source families preserve each instance host. No canary profile values
or raw bodies are retained.

## Seed-first behavior

An owned seed URL now starts expansion directly in the UI, CLI and Engine.
The operator still confirms adult self-ownership before any live request.
Name-only searches keep the shortlist and profile-selection step. A supplied
seed avoids unrelated global name searches. Exact-handle matches remain
unconfirmed candidates unless independent evidence supports ownership.

`http_attempts` records actual HTTP attempts, including retries and transport
failures. Each record has a URL, method, status and UTC timestamp. Handle probes
add a probe ID, platform and parent account. Headers and credentials are omitted.
`platform_probes` records queued, started and finished probes separately from
network attempts; skipped identifier namespaces and robots refusals do not
become successful profile requests. Cached outcomes do not add HTTP attempts.

## Recorded P1 evidence

The fresh run `p1-477be0904bea` used GitHub seed `akshaydamle`, with 101 HTTP
attempts, 92 returned HTTP statuses, 38 profile-endpoint responses across 27
platforms, four 403s and zero 429s. Other attempts include robots checks,
redirects and transport failures. The strict target of 40 returned profile
responses is not met. Do not count robots responses as profile responses.

Two readable additional account candidates were Chess.com and Docker Hub under
the exact handle. GitHub also published a LinkedIn link whose destination was
unresolved. None of those candidates was newly confirmed by the absent operator.
The graph's longest retained chain was one hop. An earlier run exposed Docker
site-footer contamination and a duplicate www Chess profile; both were corrected
before the fresh run. The earlier artifact is retained, not hidden.

The run's source hash is in its JSON report. Later adapter fixes have different
source hashes; that historical run does not certify subsequent source changes.

## P2 checks

Run `scripts/check_platform_canaries.py --live --out data/canary-check.json`
from the extracted folder, with the package importable in the Python environment.
Only the five developer handles authorized in the objective are used. The
checker does not build graphs or follow account links. Raw responses and
extracted personal values are not saved. Endpoint, HTTP status, timestamp,
response hash, evidence hash and extraction outcomes are retained.

The initial 55-entry run recorded 11 PASS. Rechecks added Keybase, Bluesky and
crates.io, bringing the observed count to 14. A subsequent channel-bound YouTube parser
passed, bringing the observed count to 15. Optional display-name absence no
longer rejects a bound account identifier. Crates uses its user API and checks
the provider's GitHub-username-match flag rather than guessing a GitHub URL.

PASS means the canary account's response was parsed, not that the canary owns
other accounts with the same handle. Thirty PASS platforms have not been shown.
Bot checks, robots refusals, inaccessible APIs, identifier requirements and
remaining parser failures stay separate. No access bypass is attempted.

These checks do not create recorded fixtures. P8's fixture requirement is still
outstanding. The original two-line router and most generic HTML integrations
remain; P3 is outstanding. Email, Docker and CI requirements are also outstanding
for this autonomous session. Existing reports are not evidence of new work on
those backlog items.

## Subsequent P2–P5 continuation

The current source passed 264 tests and 112 subtests. A fresh positive-contract
check recorded 21 PASS and one X BLOCKED-AUTH, with source and registry hashes
unchanged throughout. The other 33 registry outcomes remain historical blocked
or failed checks, not new positives. The 30-platform bar is still unmet.

A new self-audit run, `p1-30ad8b543e25`, used the same source as the 21-positive
check: 101 HTTP attempts, 91 returned statuses, 38 profile-endpoint responses
across 27 platforms, four 403s and no 429s. It retained four additional account
candidates: unresolved LinkedIn plus readable Chess.com, Docker Hub and Kaggle.
No new ownership confirmation was obtained. Its longest chain was one hop.

The five original legacy registry entries now use direct async adapter functions.
Six additional JSON API entries now have direct request, parsing and quotation
functions: Dev.to, Hacker News, Chess.com, RubyGems, Bluesky and Gravatar. There
are now 29 distinct platform-specific functions with their own HTTP calls; shared
HTML/structured adapters and generic WHOIS JSON parsing remain, so P3 is partial.
The pre-stable-ID full-registry recheck passed all six new functions and recorded
22 PASS, four FAIL and 29 access/authentication/identifier restrictions. No canary profile bodies or extracted personal values
were retained. Hacker News links are parsed from the bound about-field HTML;
visible Gravatar account links are retained while hidden entries are skipped.
X
uses the bearer-token contract and clean local refusal. Public suffix grouping
uses the pinned bundled PSL and passes all four requested cases. See
[adapter/auth/source-family guide](ADAPTER-AUTH-AND-SOURCE-FAMILIES.md).

P6 now connects five additional public channels, for seven total. An optional
oracle channel adds a Mozilla account-status adapter, one of the requested twenty
sites. It requires the delivered-code grant plus global enablement, per-site
opt-in and warning acknowledgement. One attempt, a five-second deadline, a shared
one-per-second reservation and refusal of redirects are enforced. Only an
existence-boolean projection is saved. Microsoft and Auth0 are code-owned lockout
exclusions. No live verified-mailbox oracle acceptance or recorded oracle fixture
is claimed, and the twenty-site forgot-password-flow requirement is incomplete.
The public-protocol check recorded a keyserver 404, a positive GitHub
commit parse and a reserved-domain RDAP response with no match; one filtered
RDAP fixture is shipped. Positive recorded-fixture coverage remains incomplete.
P7 adds a background mailbox job, separate persistent results, a per-site table,
channel filtering and CSV export. Synthetic localhost tests cover the API and
entered-code gate; these do not establish real email delivery or a real verified
mailbox audit.

P8 now adds 20 distinct recorded platform cases (19 adapter error/access replays
and one Vimeo legacy-resource routing replay), alongside
the existing recorded RDAP replay test: 21 of the requested 30 cases. These are
not positive profile acceptance tests. The 27 platform receipt copies come from
the authorized own-seed run, with 18 IP literals redacted and nonessential
headers omitted. Both original and stored body hashes identify the transformation.
The missing nine email-channel recorded cases remain outstanding. The recorded
PyPI HTTP-200 Client Challenge exposed a classification defect: explicit challenge
titles now remain blocked during both new fetches and cache replay.

P9 now declares Discord owner OAuth2, matching the actual identify/connections
endpoints; it refuses missing tokens locally as BLOCKED-AUTH. The requested bot
token label would be incorrect for these endpoints. Positive OAuth acceptance
remains synthetic. P10 adds Docker/Compose configuration and a container listen
option. Compose validates, but Docker build fails because the daemon pipe is
missing; Desktop startup also fails because its Windows registration is absent.
P11 adds a tests-and-synthetic-evaluator workflow plus an equivalent local runner.
See [container and CI commands and proof limits](CONTAINERS-AND-CI.md). Remote CI
and container execution are not claimed.
