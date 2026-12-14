**Readiness correction:** The earlier completion conclusion below was overstated. Shreya’s live case exposed discarded public post evidence and insufficient discovery coverage. This document is retained as a historical engineering checklist, not proof of complete discovery.

# Connected-account engine goal: completion audit

Objective: discover and follow published linked-account information like the reference Connections panel across sites/apps, preserving strong connection evidence and useful account information.

| Required behavior | Current authoritative evidence | Result |
|---|---|---|
| Accept new names or public profile seeds and search the net | Existing intake/URL-first browser checks and tests; current fresh-cache 0.7 run uses the previously authorized real GitHub seed with three actual Groq responses | Proven |
| Extract connected-account lists, labels, stable IDs, provider verification and sources | providers/connections implementation; Discord owner-match, duplicate-ID and payload tests; actual Mastodon organization API returned four timestamp-verified field links | Proven capability; live Discord access remains configuration-dependent |
| Follow published links across changing aliases | Changed-alias three-hop regression; actual GitHub social_accounts→LinkedIn edge in CURRENT-LIVE-PROOF.json; actual Mastodon→homepage→Mastodon reciprocal link receipts outside ZIP | Proven; inaccessible destinations stay unknown |
| Preserve accounts that lack public URLs | Distinct ID-only graph nodes, source edges and lookup facts; same-name/different-ID tests and labelled synthetic browser verification | Proven; no fabricated public URLs |
| Retrieve useful returned account facts | Current real run retains 15 sourced facts; fresh GitHub and Mastodon API checks returned five each; inspector ID/name/creation-date verification; Steam public/private and memberSince regression paths | Proven; unavailable fields are not invented |
| Keep strength grounded in source evidence | Provider flags/timestamps and observed reciprocity are separate from human identity arithmetic; current real LinkedIn support calculation caps at 0.64; ID-only nodes are explicitly unscored | Proven; 100% human-identity probability is not asserted |
| Handle failed, rewritten or ambiguous discovery | HTTP/error, foreign-account, malformed-data, exact-handle and unconfirmed-email fan-out regressions; live run remains insufficient-evidence rather than a fabricated match | Proven |
| Ship a runnable, reviewable engine | 126 passing Python tests; six UI assertions; seven fresh-environment install/CLI/evaluator/intake checks; installed hash matches current real run and source | Proven |

The engineering objective is achieved: the engine retrieves real published connection information, follows supported references, returns sourced account facts, distinguishes verification/reciprocity from identity confidence, and produces a runnable package and graph. This is the generalized capability requested using the screenshot as an example; the screenshot owner was not investigated and image labels were not converted into guessed URLs.

Coverage and deployment conditions remain explicit in CONNECTION-COVERAGE.md and README.md. Authenticated Discord/Xbox require operator-issued service credentials and suitable permissions; no successful live authenticated retrieval is claimed without them. Public sources may restrict access or omit links. Dedicated authenticated Spotify/Twitch APIs are not included; their published identifiers/URLs and supported public-page metadata remain usable. These limits are not replaced with synthetic live results or a universal-account-discovery claim. A completed cohort study is not part of this engine goal.
