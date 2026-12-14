# Engine deliverable audit

Scope: runnable engine, real self-consent network proof, operator documentation, evaluator shipment, and verified source archive. All replacements below are implemented. Conducting the supervisor's cohort study is downstream of this deliverable.

| File / function | Finding before changes | Disposition |
|---|---|---|
| `unincognito/net.py:Transport.get` | Real HTTP and response recording, but blocking urllib calls and sleeps; fails the new asynchronous-network requirement. | Replaced with asynchronous HTTPX, awaited pacing/backoff, and shared connection lifecycle. Keep synchronous command entry points as wrappers. |
| `unincognito/model.py:score` | Real noisy-OR scorer with fixed weights; not the requested log-odds model. | Replaced with fixed log-likelihood-ratio weights, explicit prior, sigmoid conversion, tier constraints, and exported arithmetic ledger. |
| `unincognito/model.py:source_group` | Groups some API/profile aliases, but generic pages on one personal domain can count separately. | Consolidated source families across domain pages and recognized account/API aliases before scoring. |
| `unincognito/engine.py:seed` | Name/context discovery exists, but operator-provided seed-profile URLs are not an intake option. | Added explicit owned seed profiles, retained in the consent record; ground truth stays evaluator-only. |
| `unincognito/store.py:enroll`, CLI/browser enrollment | Consent is enforced, but signed-document selection is mandatory even when the operator explicitly confirms self-consent. | Added recorded operator confirmation, adult attestation and timestamp as a valid intake path; signed-note hashing remains optional. |
| `unincognito/providers.py:Providers.search/profile/commits` | Real Brave/Groq/GitHub/GitLab/Keybase/HTML parsing. No canned production results. Blocking calls inherited from transport. | Converted provider calls to async with sync wrappers for CLI diagnostics. |
| `unincognito/engine.py:probe_handle/pivot_email/keybase_proofs/domain_records` | Real chaining, bounded investigation, retained receipts and explicit failures. | Awaited provider calls and overlapped independent platform probes. |
| `unincognito/proofs.py:verify_binding` | Real local Ed25519 verification; unsupported OpenPGP packets fail closed. | Retain the implemented, documented cryptographic scope. Unsupported packet types are not successful fake proofs. |
| `unincognito/server.py:serve`, `static/app.js` | Real enrollment/scans/history/export, graph, inspector and empty/loading/partial/error/refusal states. No fake live scan path. | Retained and adapted to revised consent and async engine. |
| `unincognito/evaluation.py:evaluate/metrics/report` | Real evaluator reruns all variants, freezes actual receipts, and compares separately held account lists. | Shipped and documented for the operator; update outputs for the new scorer. Cohort execution is downstream. |
| `scripts/build_synthetic.py:build/binding` | Intentionally generated names, endpoint responses and test signing key. | Retain only as clearly labelled offline test/demo data; synthetic enrollment cannot authorize a live scan. |
| `tests/test_core.py`, `tests/test_audit.py` | Unit tests use mocks for faults, denial paths and offline guarantees. | Retain test doubles; they are not production integrations or the live proof. |
| `scripts/check_endpoints.py`, CLI `doctor` | Actual non-person API calls and recorded structured web search; not an identity-resolution demonstration. | Retain diagnostics and separately execute the authorized self-seed run. |
| `static/index.html` search field | HTML `placeholder` attribute is input hint text. | Retain; not an implementation placeholder. |
| Parser/proof exception handlers | Some `pass` statements discard malformed optional markup or unsupported metadata. | Preserve explicit unknown/failure handling; these are not stub function bodies. |

No TODO/FIXME/NotImplemented production function bodies or commented-out implementations were found. Fixed endpoint URLs, platform lists, budgets and scoring constants are actual implementation choices, not hardcoded person results. The audit includes all production Python modules, browser HTML/JS/CSS, evaluator, scripts, tests and fixtures. Build copies and bytecode are generated artifacts and are excluded from distribution.

Additional live-run findings and fixes: Providers.async_discover now performs public GitHub/GitLab name searches; Providers.async_profile_content parses GitHub social accounts and the profile README; Engine.add_page_links excludes directory neighbors and unrelated site navigation. The actual self-consent run is in docs/self-consent-proof/PROOF.md. Exact test-double/pass occurrences are listed in AUDIT-OCCURRENCES.md. CLEAN-INSTALL.json records successful isolated installation and installed-package CLI/UI/evaluator checks.
