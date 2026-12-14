# Rebuild issue and acceptance ledger

The active objective is the full redesign, discovery repair, operator self-test, and matching package. This ledger records progress, not completion. The preceding goal turn produced the requested prompt; it did not complete this rebuild.

| Location | Observed failure / impact | Repair | Evidence / remaining verification |
|---|---|---|---|
| net.py / Transport | In-memory cooldown is lost between jobs/restarts; another scan can hit an exhausted provider | Persist per-host Retry-After deadlines in the receipt cache, read on each request under the host lock | 21 focused tests pass, including a new transport refusing a different query with zero network calls; expiry/concurrency checks now pass in test_readiness.py |
| static/app.js / history handler | Browser displayed Shreya's run with Akshay selected | Synchronize subject/mode when loading history, clear stale results on subject change, disable switching while scanning | Browser verified: selecting Shreya history now selects Shreya subject and displays the matching live run |
| static/app.js / history | History exposes internal subject IDs rather than recognizable names | Resolve names from enrolled subjects | Browser verified: history entries show enrolled names |
| static/index.html, style.css | Oversized introduction, evidence below graph/controls, nested scrolling hides findings | Redesign the layout around findings and source inspection | Implemented evidence-first layout with collapsed saved-work library, optional graph, no nested record/quote scrolling, published-link list, and source inspector. Narrow browser check recovered the real chain and opened arithmetic. Desktop 1440px and narrow default layout checked; keyboard Enter activates relationship inspection and graph edges. Saved desktop-chain.jpg and narrow-intake.jpg. |
| engine.py / record_indexed_page and public_reader.py | Earlier versions discarded content URLs and lost a published destination | Retain documents and bounded URL-bound provider reading | 0.8 live rerun: 4 fresh HTTP attempts, 15 cached observations; original chain retained. Live testing exposed a mentioned third-party LinkedIn account; expansion was fixed and regression-tested. Corrected output has three visible leads, excluding the mentioned account. |
| proof_report.py / evidence pages | Heading describes every record as index metadata, including provider page renderings | Give each observation type an accurate explanation | Updated report wording. Browser-exported JSON and Markdown compared: all 12 edge quotes/sources and all node explanations match. |
| server/API and UI progress | Stage, elapsed time, provider readiness and stop reasons need coherent presentation | Added engine stage/elapsed fields and summary of actual provider/cache/access outcomes | Engine suite passes; readiness endpoint and real running-stage UI verified; no credential validation claim |
| package and docs | ZIP predates current working changes | Package final source, exclude runtime/secrets, install in fresh environment | ZIP extraction: 137 tests passed; secret scan passed. Fresh environment passed all seven installed checks, including evaluator and consent intake. Subsequent observation-type and partial-failure fixes require final package rerun. |

## Required final evidence

- Production audit of stubs, discarded/duplicated evidence, guessed identities and silent errors: in progress.
- Real live source-backed chain with request/cache accounting and complete provenance: previous current artifact inspected; final-version rerun pending.
- Intake validation, consent isolation, namesake rejection, parser trust boundaries, corrupt receipts, access/quota/budget outcomes: existing tests need requirement-level audit and affected reruns.
- Substantial redesign covering intake, progress, strongest findings, accessible chain list, graph edge inspection, history and JSON/readable export: pending.
- Desktop and narrow-pane browser inspection, keyboard checks and saved screenshots: pending.
- Evaluator verification without discovery access to truth: pending final-package test.
- Fresh ZIP installation, CLI/UI scan, proof export, evaluator and source-byte comparison: pending.
- Supervisor README, precise coverage/limitations, concise final report: pending.

The cohort study is downstream and is not used as a delivery gate. No universal discovery or complete-product claim is made.

## Current verification artifacts

- outputs/shreya-dikhonda/graph-latest.json and REPORT-latest.md: corrected 0.8.0 real-observation run. This run reused the recorded browser-open chain; it does not claim fresh retrieval of every source.
- outputs/redesign-verification/narrow-intake.jpg: redesigned narrow intake, with provider readiness and exports.
- Source ZIP extraction regression suite: 137 passed, 0 failed. JavaScript checks: 9 assertions passed.
- A fresh environment at work/rebuild08-clean-env was created for installed-package verification; all seven checks passed; final changes will be reverified before completion.

## Further self-test outcomes

Desktop and keyboard checks passed. JSON and Markdown downloads were saved under outputs/redesign-verification and programmatically compared to the displayed run: all quotes, source URLs and explanations present. Temporary viewport was reset.

Final review found missing explicit edge observation types and worker exceptions discarding partial graphs. Observation types were added to edges/inspector/proof output. A real HTTP server regression induces a worker failure and verifies its collected graph/events survive. That focused test passed. Final source/package regressions remain pending.

## Final acceptance audit additions

- Indexed Medium and ordinary blog/article URLs now remain document records with their full URLs; a Medium profile proposal is separate and soft. Regression added.
- Known directory mirrors (AeroLeads, RocketReach, SignalHire) remain directory-mention evidence instead of inflating account counts. Regression added. Unknown mirrors still require operator review; no universal directory classifier is claimed.
- Production exception inventory and handling review are recorded in PRODUCTION-AUDIT-0.8.md.
- Fresh install for the typed-edge/partial-failure code passed all seven checks. Final article/directory changes require the subsequent release-package check.
