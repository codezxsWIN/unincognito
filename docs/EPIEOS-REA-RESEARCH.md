# Epieos and REA: verified capabilities and integration boundaries

Research date: 2026-12-05. Scope: public product documentation, published terms, pinned REA repository documents, and a bounded unauthenticated documentation request. No person, email address or phone number was searched; no account was created; no authenticated session, CAPTCHA solution, private endpoint or registration-status probe was used. A later isolated REA CLI invocation was attempted and failed before capture decoding, as recorded below. No REA setup command was executed.

## Findings that affect the engine

1. Epieos documents reverse lookup **from a known email address or phone number**. Its guide does not establish a name-to-every-mailbox discovery capability. A unified interface must preserve that distinction instead of promising all unknown email accounts belonging to a person. [Official workflow guide](https://epieos.com/blog/features/how-to-use-epieos-for-your-osint-investigations)
2. A supported Epieos integration route exists: its Custom plan advertises API access. This is a vendor-provided service entitlement, not evidence of an anonymous public API. [Official pricing](https://epieos.com/pricing)
3. Epieos documents JSON, CSV, PDF and image exports. Its guide links to `/docs/api`, but that link redirected to sign-in during this inspection. No endpoint contract, authentication header, response schema or sample export was obtained. [Export/API guide](https://epieos.com/blog/features/how-to-use-epieos-for-your-osint-investigations), [API documentation entry point](https://epieos.com/docs/api), [Observed sign-in destination](https://epieos.com/auth/signin)
4. REA is an open-source analysis toolkit. It can help inspect authorized client-side behavior and recorded network artifacts. It does not supply Epieos's server implementation, platform credentials or hidden datasets. The last sentence is an architectural inference from REA's documented observation and export boundaries, not an Epieos backend inspection. [REA repository](https://github.com/morluto/rea), [Pinned browser-observation contract](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/docs/guides/web/browser-observation.md)

## Epieos: what the primary sources establish

### Product claims versus verified behavior

The homepage advertises email/phone reverse lookup, live social-platform results, query privacy and non-notification. These are vendor claims. This research did not test result accuracy, platform coverage, notification behavior or operational privacy. A homepage statement is insufficient evidence that a particular account association is correct. [Epieos homepage](https://epieos.com/)

The guide describes access-tier modules, follow-up links, exports and an organizational API. The inspected text publishes no scoring formula, training data, model architecture or weights. It does not specify an internal Epieos model to reproduce. This does not establish that Epieos uses no machine learning. [Official workflow guide](https://epieos.com/blog/features/how-to-use-epieos-for-your-osint-investigations)

### Access and ownership

The current terms describe a commercial cloud service for professional/business customers, with visitor, member and subscription access. Section 4.2 says Epieos does not verify displayed source information and does not guarantee source availability. Sections 7 and 9 restrict automated website queries and reserve the platform's software and algorithms to Epieos; they also restrict copying, source extraction and competing-product use. Those published conditions contradict a blanket assertion that Epieos itself is open source or freely reusable. This note reports the text; it is not a legal opinion about a particular jurisdiction or authorization. [Current terms, sections 4, 7 and 9](https://epieos.com/terms)

The public pricing page places API access in the Custom offering alongside increased limits and private modules. It does not provide a callable API schema. The general website automation restriction and the separately offered API should be treated as distinct access surfaces, with actual API rights and scope determined by the vendor-provided contract. [Official pricing](https://epieos.com/pricing)

The API documentation entry point redirected to a password-free magic-link login page. That page requires confirmation of professional/business capacity and acceptance of terms. No login or agreement was performed. Authentication is therefore a verified documentation boundary in this research; there is no basis for inventing an endpoint or calling the web application an undocumented free API. [API documentation entry point](https://epieos.com/docs/api), [Sign-in page](https://epieos.com/auth/signin)

Epieos's privacy policy distinguishes client-account/browsing data from its role processing lookup data for clients. Its DPA lists researched identifiers and search results among processing categories. These documents are separate from the homepage's query-retention marketing claim; this inspection did not independently audit retention or deletion. [Privacy policy](https://epieos.com/privacy), [Data processing agreement](https://epieos.com/dpa)

## REA: pinned source and relevant contracts

Inspected repository revision: [`0de82e59ed71672bc5a27b71d94c36ecd10cda87`](https://github.com/morluto/rea/commit/0de82e59ed71672bc5a27b71d94c36ecd10cda87), retrieved from the GitHub commits API on the research date. Its `package.json` identifies `rea-agents` version `7.0.0`, with `rea` and `rea-agents` CLI entry points. It requires Node `^22.23.4 || ^24.22.1 || >=26.12.1`. The existing Node `24.18.0` did not satisfy that range, so the invocation below used a separate Node `24.22.1` executable. [Pinned package metadata](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/package.json)

REA-authored code is MIT licensed. The repository separately preserves third-party notices and external-tool conditions. The license for REA does not license the software or data being inspected. [Pinned MIT license](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/LICENSE), [Pinned third-party notices](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/THIRD_PARTY_NOTICES.md)

| REA surface | Documented contribution | Limit relevant to Unincognito |
|---|---|---|
| `inspect_web_page`, `observe_web_session` | Bounded browser observations, source/resource inventories and ordered navigation/network metadata through an externally owned CDP browser. | Client-side observations do not establish complete backend behavior. REA describes the passive capability separately from general browser automation. [Browser-observation contract](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/docs/guides/web/browser-observation.md) |
| `inspect_web_network_capture` | Offline inspection of retained captures, including HAR 1.2 and SAZ, preserving producer ordinals, coverage and decoding limitations. | It does not fetch recorded URLs or create a live lookup source. Historical content remains historical evidence. [Network-capture contract](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/docs/guides/web/web-network-captures.md) |
| `observe_web_execution` | V8 coverage and request-to-source associations during a bounded observation window. | Instrumentation affects execution timing; source associations do not prove UI causality, and missing coverage is unknown. [Runtime attribution contract](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/docs/guides/web/web-runtime.md) |
| `export_web_scripts` | Exports captured scripts and a verified manifest for static JavaScript analysis. | It exports retained client-side bytes; it does not fetch missing dependencies, reconstruct source maps or recover server code. [Script-export contract](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/docs/guides/web/website-script-export.md) |

REA's evidence conventions are useful engineering references: preserve origin, hashes, timestamps, coverage, excluded data and explicit limitations. Using those conventions does not require bundling the whole toolkit into the runtime engine. That is an integration recommendation, not a claim made by Epieos.

## Concrete integration decision for one engine

One scheduler and one evidence graph can accept results from independently implemented public-source adapters, owner-authorized data, and a documented vendor adapter. Separate source implementations remain useful internally because each has different authentication, rate limits and evidence authority. They need not appear as separate products or investigations in the operator interface.

For Epieos specifically, the substantiated options are:

- **Vendor API adapter:** only after the applicable API contract, credentials, permitted scope and response schema are available. Its output must remain vendor-reported evidence until supported by an independently fetched public destination. Missing configuration must remain `not_configured`, not an account-absence result.
- **Owner-authorized export import:** the official JSON export could enter the same evidence graph, retaining the original file hash, collection time, module names and vendor origin. An actual export sample is required before implementing or claiming a compatible parser. The cited guide establishes export formats, not their exact schema.
- **Independent public evidence:** continue processing published profile emails, account-owner public metadata and explicit cross-links through existing adapters. Do not convert same-name or same-handle matches into proven mailbox ownership.
- **REA-assisted engineering:** use authorized local captures to inspect Unincognito's own UI and validate evidence capture or parser behavior. An offline capture importer is an analysis input, not an email-discovery source.

These recommendations do not include private account-registration enumeration, password-reset tests, harvesting another person's mailbox, or bypassing authentication/security controls. No implementation of those behaviors was researched or performed.

## What remains unknown

- Epieos's exact server-side algorithms, dependencies, platform-specific detection logic and any internal statistical model.
- Current API authentication, request/response schema, errors, module identifiers, quotas, costs and redistribution terms under an actual customer agreement.
- Export schema and whether exports include original source URLs, quotations, per-module collection times and sufficient provenance for reproducible verification.
- Live correctness, false-positive behavior, completeness and coverage on any authorized evaluation subject; no subject lookup was performed here.

A direct standard-library request for Epieos's public homepage returned HTTP 403 during inspection. Public documents were available through the web research tool. The 403 was not retried through a bypass and is not evidence about any person's account status.

## Actual runtime observation

The npm releases `rea-agents@7.0.0` and `node-win-x64@24.22.1` were installed under a separate local work directory, with lifecycle scripts disabled (`--ignore-scripts`). The system Node installation and the Unincognito runtime were not replaced. The isolated Node executable returned `v24.22.1`.

One unauthenticated GET to `https://epieos.com/docs/api`, at `2026-12-05T13:52:57.944001+00:00`, returned HTTP `403`, a 770-byte HTML JavaScript challenge and no redirect. Response-body SHA-256: `0e8b59f33e4eb8434e86df8d67a277482834c9f7259d764ce3ca7f8c424ab21e`. No challenge script was executed. No retry, credential or subject identifier was sent. One `Set-Cookie` header was omitted from the retained HAR, and the raw challenge body remains a local observation rather than a redistributable API sample. [Exact observation metadata](evidence/epieos-rea-20261205/http-observation.json)

The actual CLI command shape was:

```text
<isolated-node.exe> <rea-agents>/scripts/rea.mjs inspect-web-network-capture <local-public-docs.har> har --json
```

It exited `1` before decoding the HAR. The emitted error has `code: execution_failure`, `provider_id: har`, `operation: inspect_web_network_capture`, and `phase: decoder`. Its diagnostics say Windows Application Control refused to load the manifest-verified `rea-windows-x64.node` module and that reinstalling the matching file will not help. The original machine policy was left intact. [Verbatim CLI error JSON](evidence/epieos-rea-20261205/rea-inspection-error.json)

The CLI retained only a partial file-snapshot observation: 4,703 bytes, SHA-256 `95a492e0a6745d7273dd51052c4b4c257519d16e9dba3d206e0b97c68b62aaeb`. This is evidence of an attempted inspection and its failure. It is not a decoded capture, a successful Epieos query, an API schema, a recovered server model or a compatible vendor adapter. REA's documented offline capture command does not fetch the URLs in a retained capture. [Pinned capture contract](https://github.com/morluto/rea/blob/0de82e59ed71672bc5a27b71d94c36ecd10cda87/docs/guides/web/web-network-captures.md)

## Verification performed

- Read first-party Epieos homepage, pricing, workflow guide, terms, privacy policy and DPA.
- Followed the guide's actual API-documentation link and observed its sign-in redirect.
- Retrieved REA's exact main-branch revision through GitHub's public API, then inspected package metadata, license and documentation pinned to that revision.
- Installed the pinned REA package and a supported Node executable in an isolated work directory without lifecycle scripts; ran the documented offline HAR inspection command and preserved its Windows-policy failure verbatim.
- Captured one unauthenticated documentation response with explicit exclusions; did not capture a browser session, change authentication/security settings, call an Epieos lookup or run email/account enumeration.
