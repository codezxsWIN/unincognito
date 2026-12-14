# Email-seeded public discovery

An email seed connects three sources. HIBP returns historical breach metadata when a valid API key is configured. Gravatar returns a published profile and its HTTPS links using the normalized email’s SHA-256 hash. The existing search provider runs the quoted email plus scoped searches on GitHub, Pastebin, Keybase, Trello, Disqus, Medium, and GitLab.

Returned URLs are fetched once. A 403 or 429 permits one archive lookup using the 2024 Wayback route; accepted historical evidence retains the actual capture date and original URL. The extractor records the email-containing line, handle-shaped strings, platform links, a content hash, and the collection time. Every search query has an outcome, including no results, rate limiting, and budget exhaustion.

Discovered handles feed a saved queue before expansion begins. Each handle is searched on up to ten shape-compatible platform domains. Pages returned by search can supply wave-three handles. Expansion stops after wave three or the shared request/deadline limit. The scheduler fetches URLs obtained from search or published data.

## Run

```powershell
$env:BRAVE_SEARCH_API_KEY="your-search-key"
$env:HIBP_API_KEY="your-hibp-key"
python -m unincognito scan --email "you@example.org" --context "Your Name, Your City" --adult --confirm-consent --anonymize --budget 100 --out data/email/graph.json
python -m unincognito serve --port 8773
```

The directory contains `graph.json`, `email_discovery_evidence.json`, and `discovered_identities.json`. Open the saved run in the local UI and select a graph edge to inspect provenance. Findings filtering applies to both tables, which provide CSV exports.

## Interpretation

A HIBP record establishes what that provider reports about exposure on a date. A Gravatar response establishes that a public profile was returned for that hash. A fetched page establishes that its captured content contains a string and nearby handles. These observations leave ownership and current account activity unresolved. Extracted handles and links remain reviewable leads. Empty searches and missing profiles leave other services unassessed.

LinkedIn, Google, Apple, Facebook, Microsoft, X, Instagram, and TikTok have no dedicated public email-to-profile mapping channel in this build. Public search can still return pages that mention these platforms. Coverage depends on indexing, provider quotas, robots policies, page accessibility, and budget. Rate-limit outcomes are reported per query; their proportion varies by provider and run.

## Data flow and privacy

HIBP and the search provider receive the email string. Gravatar receives its normalized SHA-256 hash. Local request metadata uses the email hash, and the email appears in the seed node. `--anonymize` replaces email strings, subject labels, and extracted handles consistently in exported graphs, tables, queue checkpoints, and logs. URL hosts stay visible while handle paths are masked. HIBP keys stay outside logs and exports.

Original response bodies remain private local replay receipts. Treat the local data and receipt directories as sensitive research material and share the anonymized exports deliberately.
