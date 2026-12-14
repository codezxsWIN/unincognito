# URL and evidence rebuild — verification record

The new durable goal covers URL correctness, stronger public evidence discovery, useful inspection, durable interrupted-job handling, installed operation and honest verification. The previous production-readiness claim remains withdrawn.

## Current repair findings, 15 November

This section supersedes earlier test counts below. No production approval or complete-account coverage is claimed.

| File / function | Reproduced defect | Implementation |
|---|---|---|
| model.py / canonical; store.py / enroll_digest | Generic queries, encoded separators, host aliases and submitted seed URLs were rewritten or merged. Medium article paths could invent profile roots. | Exact intake URLs survive; generic resource keys preserve meaningful URL components; Medium articles remain documents. |
| net.py / redirect transport and cached; providers.py / async_profile | Relative links resolved against the pre-redirect host; replay lacked final-address provenance. | Redirect trace and final URL are persisted; parser uses final URL; old untraced redirect receipts require refresh. |
| net.py / state_for | GitHub's ordinary octocaptcha feature flags caused a real HTTP-200 public profile to be classified blocked. | Challenge detection uses actual gate titles/forms/visible prompts, excludes scripts; saved false positives can be reclassified with explicit replay provenance. |
| engine.py / record_post_author_context, consume_public_records, async_inspect | Useful author headers/bylines were omitted or overwritten; body mentions could be confused with authorship. | Exact author-name plus supplied-context matching, standalone Medium byline extraction, merged source-bound facts and separate rendering observation types. |
| engine.py / async_expand | Early ambiguity gates skipped the public social fields and README that could resolve ambiguity. | Read published GitHub fields before deciding on guessed-handle and commit/email expansion; unconfirmed email search hits remain hypotheses. |
| providers.py / async_profile_content | Every LinkedIn/X/GitLab README link was a hard ownership claim, even a mentor credit. | Retain actual source lines; only explicit self-labelled README links become ownership claims; official social-account fields remain separate published claims. |
| providers.py / ProfileHTML; engine.py / add_page_links | Hosted directory pages inherited corporate navigation/footer and sitewide rel=me links. | Suppress generic hosted-page navigation/footer links, distinguish personal self-labels, omit unclaimed outbound pivots from uncorroborated hosted pages. Personal root-site footer links remain readable. |
| model.py / source_family | Regional and main-host versions of one profile counted as independent evidence. | Generic subdomains share a conservative DNS-suffix scoring family; known platform account families remain account-specific. Resource URLs stay separate. |

The generic family policy intentionally may undercount independent tenants or country-suffix sites: it uses the final two DNS labels, not a public-suffix ownership database. It prevents mirror aliases from manufacturing confidence, but is not a claim that every tenant has the same owner. Tests claiming independence now use different domains, rather than sibling subdomains.

The audit found no production TODO, NotImplemented or mocked adapter branch in the Python application. The lone bare pass is the server's normal KeyboardInterrupt handler, followed by server_close in finally. Offline recordings and synthetic fixtures are explicit execution modes, not a replacement for live calls. Absence of stubs does not establish discovery quality.

Real current-case artifacts are stored separately in outputs/discovery-verification; each records its engine-source hash, full event ledger and cache accounting. Fresh owned-profile HTTP receipts prove the anti-bot classification and redirect repair independently of full-search results. Current real runs still contain inaccessible sources and unconfirmed namesakes; no accuracy or recall metric is inferred without ground truth.

Browser verification inspected Shreya's real saved run: the list and inspector show the same author name, NMIMS author-header quotation, original post URL, response hash and support arithmetic. Two author headers remain one scoring family. Screenshot: outputs/redesign-verification/current-source-context.jpg. Further final package and acceptance proof remains required for goal completion.

Current verification: 176 Python tests pass, nine JavaScript assertions and six scan-recovery scenarios pass. Three real authorized reruns on the same engine source produced:

| Input | Actual request attempts | Cached observations | Account/probe nodes | Evidence edges | Result |
|---|---:|---:|---:|---:|---|
| Shreya, name and supplied context | 3 | 17 | 6 | 11 | insufficient evidence |
| Owned GitHub starting URL | 2 | 24 | 12 | 20 | insufficient evidence |
| Akshay, name and supplied context | 10 | 33 | 21 | 36 | insufficient evidence |

Rejected requests such as robots denials or active provider cooldowns appear in the event ledger but are not network attempts. Cached body observations retain their original timestamps. These are real network-plus-cache runs, not wholly fresh rediscovery. Markdown proof reports sit beside each current JSON artifact. Regional-profile confidence dropped from 0.84 to 0.6225 after the family fix; no supposed independent support from the mirror remains.

Connection inspection now also pairs distinct profiles publishing the exact same destination, with both source receipts. This exposes the nonlexical GitHub-to-LinkedIn clue without adding identity evidence or score. It does not establish common ownership. Facts, connection claims, reverse-link receipts and authenticated lookups use the same local receipt inspector; authenticated API URLs are not presented as ordinary working public-source links.

Latest build: 180 Python tests pass. Connection destinations now preserve their exact published www/path/query form, separate from account IDs, and the source account URL preserves observed case. Browser verification checked actual href attributes and opened the hash-verified social-account receipt. Identical bodies observed for different requests are labelled with their respective request URLs, avoiding misleading attribution of one account's request to another.

An empty-cache Shreya run made 13 real HTTP attempts with zero cached observations, recovered two profile leads and indexed documents, then received a provider 429 before page reading. Inspection of the actual structured error established daily token allowance exhaustion. This exposed scheduling that spent quota on context queries before verifying the first strong lead. The engine now reads the best eligible evidence page immediately after the first exact-name search. Later indexed hits cannot overwrite the stronger already-read page record, its links, receipt hash or quotation; separate indexed observations are retained. Three new regressions prove this ordering and retention behavior. A second empty-cache attempt truthfully returned error when the same provider quota prevented even the initial name search; it is not a successful fresh chain or evidence of account absence.

The final engine source also completed a genuinely empty-cache owned-GitHub run: 10 HTTP attempts, zero cached observations, five account/probe nodes and five evidence edges. It retrieved the actual public GitHub user/social-account responses and retained the exact published LinkedIn destination. The result remains insufficient-evidence because inaccessible LinkedIn and other endpoints do not establish human identity. Artifact: outputs/discovery-verification/owned-empty-cache-current.json; readable proof sits beside it. The three-case warm runs above predate the evidence-first scheduler; their recorded engine hashes identify that distinction.

The new scheduler's successful empty-cache post-reader path is not live-proven while the provider's token allowance is exhausted. This is a remaining verification gap for the full quality goal, not a cohort-study requirement. The runnable source and evaluator can be installed independently of that external allowance.

## Final source verification superseding the earlier quota gap

The documented configurable openai/gpt-oss-120b browser-search model completed a new empty-cache run on the frozen source: 29 actual HTTP attempts, zero cached observations, six account/probe nodes, twelve evidence edges and nine retained public evidence pages. The engine source hash is 16c9b17c9416b296791aa6f29c35c967ea4093dc39ae67f51c9e7e6d49dd40e4. Earlier unsuccessful 20B requests remain recorded and are not relabelled as successes.

The engine now follows actual published article/shortener references explicitly when its provider did not already open them, within two follow-up attempts and the six-reader-attempt run budget. It avoids re-requesting pages already returned in the current provider record. It retains cross-request upstream references, quotes and hashes, and an article byline can corroborate only an independently observed matching profile. No article URL creates a profile. Tests cover unanchored sources, unrelated references, duplicate reads and the no-invented-profile rule.

The final real chain is the author-attributed LinkedIn post, literal Read here short link, literal Medium destination and actual article byline. All 22 stored response bodies and four rendered evidence quotations were verified independently; the quote check strips provider line prefixes and normalizes whitespace. LinkedIn support is 0.6225 and Medium remains capped at 0.64. This repairs missing evidence without asserting additional confirmed accounts.

Current checks: 184 Python tests, nine JavaScript assertions and six recovery scenarios pass. Browser verification inspected the final real run, its byline receipt, per-source request metadata, exact URLs, upstream document references and arithmetic. Markdown export now includes the document ledger, published links, upstream receipts, sourced facts and connection records as well as scored edges. JSON retains the complete run. The current acceptance audit is CURRENT-REPAIR-ACCEPTANCE.md; historical sections above record the investigation rather than current unresolved work.

## Reproduced from current records

- The owned GitHub run stores normalized profile keys as display/fetch URLs. canonical() drops www, forces HTTPS, strips queries and rewrites certain content paths. Normalization is not proof that the transformed address is the observed or working URL.
- Indexed article paths could create profile candidates without an observed profile reference. A linked Medium article could likewise manufacture a profile URL.
- Search-provider API endpoints are displayed as ordinary Open source links despite requiring API authorization; inspectable local receipts are needed.
- Provider-assisted content reading is limited to selected LinkedIn posts and shallow exact-slug attribution. Broader public evidence reading remains required.
- Running jobs are in memory; browser reconnection does not provide durable process-restart recovery.

## First repair

Candidates now retain observed_urls and fetch_url separately from their canonical identity key. Exact observed schemes, hostnames, path case and queries survive inspection requests. Guessed handle probes are stored under probe_urls rather than described as published references. A later published URL replaces a guessed fetch target. Profile inspector/list links use the preserved URL.

Indexed articles remain documents and do not generate a profile candidate solely from the article path. Provider-rendered article linkage can add context to an independently observed profile, but cannot invent one. These rules are generic and contain no person-specific branches.

The focused regression cases cover original URL preservation, actual provider-call arguments, probe/reference separation and article/profile separation. Final live/browser and installation verification remain pending for the new goal. Tests are supporting checks, not production approval.

## Remaining work

Audit encoded-path/query identity collisions and all URL construction; inspectable local receipts instead of unusable authenticated endpoint links; broader bounded public-evidence reading and authorship/linkage handling; evaluate actual missed sources and namesake rejection; durable job interruption/recovery; runtime/browser/export consistency; package/install/real-run evidence and a requirement-level acceptance audit. The source ZIP is not yet the final build of this goal.

## Receipt inspection repair

Authenticated provider endpoints are no longer presented as ordinary source-page links in the inspector and published-link list. A run-bound local receipt endpoint checks current consent, confirms the response hash is referenced by the run, and verifies the stored body before preview. Request headers/credentials are not returned. Corrupt, unrelated and malformed receipt requests are rejected. Generated answer text and reasoning are excluded from Groq previews; only executed-tool records are shown, labelled as extracted from the complete hash-verified response. Response data is rendered as text, not HTML. Previews are bounded and disclose truncation.

Tests cover hash integrity, run binding, consent revocation, invalid hashes, exclusion of generated URLs/reasoning, and the authenticated real HTTP endpoint. Browser verification opened the existing real search receipt and showed the executed results without its fabricated final-answer URLs. Saved screenshot: outputs/redesign-verification/saved-response-inspection.jpg.

Further finding: this historical executed search record contains arguments with source=news, despite the intended general public-web scope. Search completeness/source selection and empty snippets must be diagnosed against fresh executed-tool arguments; prior cached titles do not prove broad web coverage. This is an active discovery-quality issue, not a completed repair.

## Fresh search-scope diagnosis

Three real self-subject API requests compared the original prompt, omission of source filtering, and the corrected exact-query instruction. The first executed source=news. The intermediate request omitted that filter but removed the name's quotes. The corrected request preserved the exact quoted query and executed source="". It still returned ten empty snippets and multiple namesakes; no coverage or identity accuracy improvement is claimed from a prompt change alone.

Groq parsing now records executed query, source filter, exact-query match, result count and empty-snippet count. Filtered or rewritten/unverifiable searches retain valid leads but become explicitly incomplete (state unknown), preventing exact-handle rarity credit. Metadata is preserved in request events and exported with the graph. The fresh diagnostic artifacts are under outputs/discovery-verification. This replaces the earlier hypothesis with observed evidence.

Official provider documentation consulted: https://console.groq.com/docs/tool-use/built-in-tools/browser-search. It documents server-side browser search but does not establish our desired query/filter behavior; actual executed arguments were used to verify that behavior.

Next discovery work: bounded reading of more relevant public sources, actual profile-route validation (including malformed search results), context-based namesake rejection and useful evidence extraction. The new goal remains active.

## Broader public-source reader

Provider-assisted reading now applies to published profiles reached from owned seeds or root name-search leads, not only indexed LinkedIn posts. Outgoing profile/site links require an owned-seed linkage path or a name-plus-context match. Uncorroborated namesakes remain document evidence without outgoing account expansion. Child pages mentioned by a profile do not inherit its ownership automatically. Provider renderings retain a separate observation type and do not change failed direct access into an HTTP success. Guessed probes are not sent to the reader. Six distinct page-reader attempts per run bound the added work, with original URLs retained.

Reader parsing records both requested and returned URLs for explicit same-path host aliases/HTTP upgrades returned by the provider. Path/query substitutions remain rejected. Generic web targets can be retained when published as explicit personal-site links by an anchored/contextual source. Article paths still cannot manufacture profile URLs.

Route validation now recognizes observed numeric Stack Overflow user-profile paths while retaining unsupported /users/... shapes as unresolved document URLs. They are not counted as accounts or reported absent. No numeric ID is invented from a display name. Stack Exchange's API also supports username lookup; this change does not claim every unsupported web route is invalid. Primary reference: https://api.stackexchange.com/docs/users-by-ids.

Validation: 154 Python tests passed, plus nine UI assertions and four scan-recovery scenarios. New cases cover contextual changed-alias links, personal sites, namesakes, owned-source links without lexical name similarity, unrelated linked-page claims, guessed-probe exclusion, page budget, returned aliases and unresolved URL shapes.

A real owned-seed end-to-end run made ten fresh HTTP attempts and reached the new LinkedIn reader path, but the provider returned no usable page records. Its generated access-failure answer was discarded. This is a recorded limitation, not successful discovery. Artifact: outputs/discovery-verification/owned-seed-broader-reader.json. A separate live component check of the owned GitHub page is tracked separately and is not relabelled as a full scan.

Owned GitHub live component result: one fresh provider API call returned the exact owned page with a name and college description in a URL-bound browser.open record. No outbound links were exposed in that rendering, and no new accounts were claimed. Artifact: outputs/discovery-verification/owned-profile-reader-component.json. Both live verification processes exited successfully. The source ZIP remains a prior snapshot while this goal is active.

## Durable interrupted-run handling

The server persists initial and progress snapshots before making them visible. Startup converts unfinished loading records to interrupted records without dropping graph/events or changing original creation order. A process-held exclusive data-directory lock prevents a second server from incorrectly marking a still-running job interrupted. Operating-system lock release after process death was tested.

The browser restores interrupted work when no job is active and offers Restart from saved inputs. Restarts validate same subject/mode and current consent, create a new run with restart_of, and leave the original interrupted. Run history now includes state and mode. Persisting terminal errors has its own failure path: storage failure becomes visible without discarding the last committed snapshot or leaving an apparently-running job forever.

Verification includes a real child-process kill/restart test, concurrent-server refusal, exact retained graph/events, changed-mode restart rejection, linked new-run execution with zero network calls, and storage-failure injection through real HTTP. All 156 Python tests passed before the final metadata-read optimization; focused/final checks follow. Five JavaScript recovery scenarios and nine UI assertions pass. An isolated synthetic browser fixture verified the actual interruption/restart UI and made zero network requests. Its result is in outputs/redesign-verification/interruption-recovery.json and its explicitly synthetic interrupted view is saved as interrupted-synthetic-run.jpg.

This is durable interruption handling and an explicit fresh run with cached observations, not serialization/resumption of the exact in-memory investigation queue. Discovery quality and remaining final installation/runtime/URL-evidence checks still gate goal completion.

Final checks for this repair: all 156 Python tests pass after the metadata-read optimization; nine existing JavaScript assertions and six recovery scenarios pass. A refused restart/start now restores the prior displayed evidence and selected subject instead of replacing it with an empty error graph. The browser's main run heading explicitly labels synthetic fixtures. The isolated recovery test service was stopped and the real operator workspace was restored on port 8766 with the durable build.
