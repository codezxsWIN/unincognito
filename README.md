# Unincognito

Unincognito builds provenance graphs for consenting-adult public-web investigations. Email, public-profile and contextual name seeds feed Tavily search, public Gravatar profiles and optional HIBP historical breach metadata. Extracted handles become search terms, with expansion capped at three waves. The SaaS adds isolated tenant workspaces, verified operator sign-in, encrypted tenant provider keys, quotas, queued scans, audit, Stripe hooks and workspace erasure. Each connection links to its evidence; public observations remain leads.

## Web deployment

Use Docker Engine/Compose and follow [DEPLOYMENT.md](docs/DEPLOYMENT.md) for secrets, SMTP and TLS setup. For a new checkout, generate private settings with `python scripts/init_deploy.py --domain YOUR_DOMAIN`, configure the TLS mail relay, then run `docker compose up -d --build`. Sign up at your HTTPS site, verify your email, sign in, and save your Tavily key in **Provider keys**. HIBP and Stripe are optional. The explicit localhost development override in the deployment guide supports testing without SMTP.

The dashboard contains consented intake, saved investigations, a centered graph with every recorded edge, a full source inspector, filtered evidence/coverage tables and audited JSON/CSV exports. Account settings support a 30-day erasure grace period or confirmed immediate deletion. Operations: [RUNBOOK.md](docs/RUNBOOK.md), [BACKUP.md](docs/BACKUP.md), [SECURITY.md](docs/SECURITY.md).

## Local CLI

Use Python 3.11 or newer. In PowerShell, from this source directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e .
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
# Edit .env: paste your Tavily key after TAVILY_API_KEY=, then save.
# Optional historical breach channel
$env:HIBP_API_KEY="your-hibp-key"
.\.venv\Scripts\python.exe -m unincognito scan --email "you@example.org" --context "Your Name, Your City" --adult --confirm-consent --anonymize --budget 100 --out data/result/graph.json
.\.venv\Scripts\python.exe -m unincognito serve --port 8773
```

Open http://127.0.0.1:8773 and choose the saved run under **Recent searches**. Launch from this source directory to load `.env`; restart the server after changing it. The local file is ignored by Git, and existing process environment variables take precedence. Tavily uses basic search with generated answers disabled. Brave and Groq are also supported: set `UNINCOGNITO_SEARCH_PROVIDER` to `brave` or `groq` and configure `BRAVE_SEARCH_API_KEY` or `GROQ_API_KEY`. The CLI and server use the same default `data` directory. For a profile seed, replace `--email` with `--profile https://github.com/YOUR_HANDLE`. For a name seed, use `--name "Your Name" --context '{"city":"Your City","occupation":"student"}'`.

## Read the output

The centered graph shows public pages, profiles, handles, archived pages, and breach records. Select an edge for its source, quotation, timestamp, hash basis, and evidence confidence. The two adjacent JSON exports contain discovery evidence and extracted identities. Both tables share the Findings filter and support CSV export.

Coverage labels successful fetches, empty or irrelevant content, missing pages, robots restrictions, authentication requirements, rate limits, parsing failures, exhausted budgets, and skipped operations. The denominator is recorded operation outcomes, including skipped work. Wire-request totals separately include robots reads, retries, redirects, searches, pages, archives, and APIs.

A matching name with missing context remains `possible_namesake`. A stated city mismatch together with a stated employer mismatch produces `excluded`. For example, Bengaluru and JPMorgan conflict with a Thane / Anix AI brief. Checked fields and reasons remain visible.

Breach evidence describes exposure at its recorded date. A nearby handle remains an unverified lead. The build provides public-web discovery with provider, accessibility, and request-budget ceilings.

The operator must hold consent from an adult subject before scanning.

The evaluator harness ships for supervisor-run evaluation; cohort recruitment and study execution are downstream work.

The recorded container validation completed 41 HTTP attempts with 4 nodes, 0 edges and no context-matching public-page evidence; this is an honest empty discovery result, not a recall benchmark. The isolated UI checks use explicitly synthetic HTTP responses. Artifacts: [live validation](artifacts/saas/phase11/live/receipt.json) and [browser checks](artifacts/saas/phase10/ui/browser-smoke.json).

See [EMAIL-SEED.md](docs/EMAIL-SEED.md), [CAPABILITIES.md](docs/CAPABILITIES.md) and [evaluation instructions](eval/README.md).
