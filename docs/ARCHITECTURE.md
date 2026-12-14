# Design

The application is Python with an asynchronous HTTPX engine plus a buildless browser UI. SQLite stores consent and run history. Content-addressed files store decoded HTTP response bodies and retrieval metadata; request credentials are never serialized. The evaluator reads ground truth separately, runs discovery without it, and only then compares discoveries to accounts.

## Search

1. Check active adult consent before creating the provider pipeline.
2. Search name plus up to three college/employer/city hints, through Groq browser search or Brave.
3. Queue candidate profile URLs by evidence strength, handle distinctiveness and hop distance. Fetch highest-value proposals first.
4. Inspect public pages, APIs, ownership links, sameAs markup, and linked personal/aggregator pages.
5. Exact-probe recovered handles on GitHub, GitLab, Keybase and X regardless of resemblance to the name or search-window saturation. A full ten-result search window removes rarity credit but never prevents the probes. When all three alternative probes succeed, retain the observations and suppress expansion of candidates supported only by that handle and contextual facts; independent links can still authorize expansion. Short/unremarkable handles cannot earn hard rare-handle evidence.
6. Search exact public email strings, including up to five attributed GitHub commit-author records per account. Check the target profile actually publishes the email before upgrading email evidence.
7. Query Keybase reverse identity claims, then verify supported service bindings before admitting hard proof evidence.
8. Inspect personal-domain ownership links and public registrant emails. Never extract registrant street addresses or phone numbers.

Budgets are 100 outer HTTP attempts including retries/redirects/robots, 14 requested search queries, 45 candidates, four hops, and a 240-second engine loop. An in-flight bounded request/retry may finish after the loop's time threshold. Public GitHub/GitLab name searches supplement web discovery. GitHub social-account fields and the profile README are parsed as additional projections of the same source family. Directory neighbors and ordinary marketing/navigation pages do not become ownership pivots. Groq controls its own internal browser operations; these cannot be counted as local HTTP attempts. Search priorities are practical heuristics, not a fitted expected-information-gain model. Name rarity is not estimated from a population dataset; contextual seed queries and handle-specific branching reduce ambiguity without pretending to measure it globally.

## Transport and receipts

Public DNS destinations and redirect targets are checked against private/reserved/metadata ranges. Credentials are only attached to their provider host. The URL and SHA-256 of a POST body identify a cached request; the original JSON request body is stored for audit without authorization headers. Cache entries also retain status, selected nonsecret headers, retrieval time, decoded response-body SHA-256, and failure state. Receipt bodies are checked against their hashes on replay. This is a local research tool; it is not a hardened hostile multi-tenant fetch proxy, and DNS rebinding between resolution and connection is a residual limitation.

Requests are paced per domain; GitHub search has a slower interval. robots.txt is honored for HTML pages. Retries respect Retry-After/reset hints within a bounded wait budget; longer backoffs become visible incomplete observations. Good/absent cache entries have a one-day live TTL. Offline mode never calls the network, including for missing receipts. A cache snapshot contains the pages available at collection time, not proof of historical ownership.

## Evidence and confidence

An edge stores parent/target, mechanism, exact extracted quotation or field value, source URL, retrieval timestamp, response-body hash, source group, hop count, whether the evidence qualifies as hard, and a plain-language explanation. Quotations from JSON are extracted field values or canonical serializations, not necessarily byte-for-byte substrings of escaped wire JSON. The original decoded body is retained so reviewers can verify extraction.

Fixed log-LR weights: seed 1.10; context 2.50; handle 2.00; crosslink 3.00; email 3.20; proof 4.00; domain 2.80. The prior log-odds is −2.0. Each contribution is weight × 0.93^(hop−1) × parent support, with the hop exponent clamped to zero for direct observations. Merge source families and identical normalized content, retain the strongest contribution per family, add contributions to the prior, and apply the sigmoid. The exported calculation ledger retains all selected terms and the exact log-odds sum.

Caps: no hard source groups ≤0.64; one hard source group ≤0.84; unknown/inaccessible candidate ≤0.64. An absent profile is rejected at zero. High requires support ≥0.85 and at least two hard source families whose parent support is at least 0.55. Probable starts at 0.65. The fixed log-LR weights are heuristics rather than fitted empirical probabilities.
Scores are recomputed on simple paths with ancestor exclusion so evidence cycles cannot amplify identity claims. Copies of similar but nonidentical text, multiple domains controlled by one actor, recycled accounts and collusion remain limitations.

## UI and exports

The interface exposes empty, loading, partial, error, complete and insufficient-evidence states. It retains rejected/unknown candidates, allows node and edge inspection, lists request outcomes, and exports graph/evidence JSON. The seed-only baseline and five removals rerun discovery, rather than deleting edges from a completed graph.

## Trust boundary

Enrollment requires operator consent confirmation and adult attestation, with an optional local document hash and an auditable timestamp. A file hash cannot verify a handwritten signature. Only the local operator can attest actual consent and completeness of the account list. Synthetic enrollments cannot authorize live requests. Revocation is rechecked before requests/cache reads. The UI's session token and host/origin checks protect a loopback research session, not an Internet deployment. Existing results are retained after revocation until the operator applies the agreed retention policy.

## Primary references

- [Groq browser search](https://console.groq.com/docs/tool-use/built-in-tools/browser-search): supported model/tool request and provider behavior.
- [Brave Search API](https://api-dashboard.search.brave.com/api-reference/web/search/get): alternative web discovery.
- [GitHub public user API](https://docs.github.com/en/rest/users/users) and [search API](https://docs.github.com/en/rest/search/search): profiles and commit discovery.
- [GitLab users API](https://docs.gitlab.com/api/users/): exact username lookup.
- [Keybase lookup API](https://keybase.io/docs/api/1.0/call/user/lookup), [signature packet](https://keybase.io/docs/api/1.0/sigs), [KID format](https://keybase.io/docs/api/1.0/kid), and [v2 binding](https://book.keybase.io/docs/teams/sigchain): proof discovery and local verification.

## Name and account-first intake

Version 0.3 accepts a new name with optional context or a supplied public profile URL directly from the search bar. Adult authorization is recorded before network access. Supplied accounts are labelled seed anchors, not independently verified identities. The engine follows supported public links, normalizes Medium account paths, and prevents unrelated root search hits from starting their own pivot chains. Evaluation excludes provided seeds from discovery denominators.
