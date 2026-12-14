# Engine verification record

The deliverable is the runnable engine, a real self-consent execution proof, operator instructions and the shipped evaluator. Conducting a supervisor's cohort study is downstream and is not an engine-completion gate.

Version 0.2 uses real asynchronous HTTPX calls with awaited per-domain pacing/backoff and fixed-code log-odds scoring. The offline suite has 61 tests, including async concurrency, global request-budget enforcement, consent confirmation/revocation, malformed API responses, source-family deduplication, log-odds arithmetic, real Ed25519 signatures and tampering, all five mechanism removals, and offline replay of a recorded real Groq response. Test doubles remain confined to unit tests and explicitly synthetic fixtures.

The actual self-consent seed supplied by the operator is Akshay Damle, Thane, NMIMS, Anix AI. Its raw live graph, recorded requests/responses and generated per-hop proof are in self-consent-proof/. This is an engine proof, not a fabricated cohort accuracy result. Initial unsuccessful/candidate-only runs are retained for audit. The final graph records its engine version and source-code hash. Scores and inaccessible-platform limitations are preserved rather than edited to make a stronger identity claim.

The UI was previously exercised through its graph, evidence inspector and insufficient-evidence state. The revised intake records operator confirmation without requiring a consent-document upload; optional documents are hashed locally. Screenshot capture was unavailable, so visual screenshot approval is not claimed. JavaScript syntax is checked with Node.

Packaging verification checks the ZIP against current files, scans for accidentally embedded Groq credentials, tests an extracted copy, and performs an install in a fresh isolated Python environment. Detailed results are recorded in CLEAN-INSTALL.json after the installation checks execute. The included Windows/Linux CI matrix is configuration, not a claim that remote CI has run.

The evaluator and its documentation are included for the supervisor to run privately. Existing synthetic metrics remain labelled synthetic. No real cohort numbers or completed-study claim are made.

Final live proof: 69 actual HTTP attempts, 34 candidate nodes and 46 evidence edges, with engine source hash matching the clean-installed package. The browser displayed the actual GitHub social-link quotations and log-odds calculation; LinkedIn remained unknown and capped at 0.64. These are execution observations, not accuracy or confirmed-identity claims. ENGINE-COMPLETION.json records the engine-only gates.

Version 0.3.0 adds the prominent name/profile-URL search form, optional context, per-subject consent reset, explicit provided-seed anchors and account-first multi-hop traversal. The current suite has 69 passing tests, including name-only intake, a two-hop supplied-profile walk, anchor semantics, unrelated-hit fan-out prevention and seed-excluded evaluation denominators. Historical v0.2 live proof and installation records retain their original hashes; a separate v0.3 install record covers the current release. New authorized third-party runs are retained outside the source ZIP.

Version 0.3.1 corrections and current validation are recorded in RELEASE-0.3.1.md and ENGINE-COMPLETION.json. Prior release observations retain their original scope and hashes.
