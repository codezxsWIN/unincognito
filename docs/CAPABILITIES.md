# Capabilities

This is public-web discovery; it does not build an identity index.

| Capability | Status | Limits |
| --- | --- | --- |
| Email, profile, and name inputs | tested | Name input needs context; adult consent is recorded at intake. |
| HIBP historical breach metadata | tested | Mocked HTTP contract and counted transport tested; production credentials remain an operator dependency. |
| Gravatar public profile and links | live-tested | Documentation sample returned HTTP 200 with 13 URLs and five registry-recognized handles; profile access can vary by hash. |
| Exact email and seven scoped web searches | tested | Uses the configured Brave or Groq provider; provider credentials, indexing, quotas, and response quality limit discovery. |
| Email-line, handle, and platform-link extraction | tested | Co-occurrence supplies leads requiring review. |
| Historical page fallback | tested | One 2024 Wayback fallback on 403/429; URL binding and capture date required. |
| Search-based waves two and three | tested | At most ten compatible platform domains per handle; queues persist before searching; requests share one budget. |
| Typed graph and evidence references | tested | Each edge references evidence; graph depth follows recorded edges. |
| Namesake gate | tested | Missing context remains unresolved; exclusion requires explicit city and employer conflicts. |
| Coverage and request accounting | tested | Operation outcomes include skipped work; wire requests are counted separately. |
| Graph UI, evidence inspector, two tables | live-tested | Browser-tested locally with a labelled synthetic graph; no identity accuracy claim follows from that UI test. |
| Shared filter and CSV exports | tested | Filters evidence and identity tables; CSV preserves the displayed observations. |
| Output anonymization | tested | Stable handle labels and email redaction; URL hosts remain visible; original receipts remain local. |
| Evaluator harness | built | Supervisor supplies consented ground truth; cohort results have not been produced. |

`tested` refers to focused automated checks recorded under `artifacts/`. `live-tested` describes the specific network or browser observation stated in the table. The release checkpoint identifies artifacts and deferred work. The platform registry supports host recognition and search-domain selection; its size does not measure successful platform coverage.

The tool provides breach dates, published profile data, page quotations, source hashes, and extracted leads. It leaves account ownership and current registration unresolved. Epieos feature parity is unmeasured. Account-reset probes, broker APIs, and a persistent email-to-identity cache fall outside the public-web release.
