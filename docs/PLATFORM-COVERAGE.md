# Platform coverage and current verification

This build contains **55 registry entries** in `unincognito/platforms.yaml`.
This is a configured coverage count, **not a claim that 55 platforms have passed
live verification**. The real acceptance bar of at least 30 working platforms is
not yet met by the available evidence.

## What happens when you search

Enter your role plus a city, college, or employer before a name search. The app
returns a shortlist and waits for you to select the profiles you recognize. No
candidate is selected automatically. A role mismatch is a warning to inspect the
source; it is not permission to investigate the namesake.

When an account's reusable handle is expanded, the engine reads the complete
registry. Initial interactive reviews propose destinations without requesting
them; selection is still required. Automatic offline runs and explicitly enabled
unattended runs execute the eligible probes. Existing request and time budgets
still apply. The **Platform coverage** tab records every applicable destination,
as well as entries requiring another identifier type. An exhausted budget is an
unresolved observation, not a completed probe.

The account graph retains sourced leads. Failed speculative probes stay in the
coverage ledger, so a long list of absent accounts cannot crowd real links out of
the graph. Their response URLs, quotes, statuses, timestamps, and hashes remain
in the JSON export. A found account with the same handle is a lead, not proof that
you own it.

## How to read the coverage tab

- `ok`: the response parser bound account fields or profile metadata to the
  requested identifier. This establishes a readable account, not its human owner.
- `absent`: an explicit missing-account response under that platform's contract.
- `blocked`, `rate_limited`, `unknown`, `malformed`: unresolved access or parsing.
  These do not establish account absence.
- `awaiting_confirmation`: a destination was proposed; no profile request ran.
- `not_applicable`: the service requires a different identifier namespace or the
  handle does not fit its syntax. No guessed URL was requested.

Stack Exchange, ORCID, Scholar and similar services use stable IDs. The engine
accepts observed profile URLs but does not turn an unrelated username into an ID.
Mastodon currently probes the configured `mastodon.social` and `mastodon.online`
instances. This does not cover every federated server. RDAP describes a domain's
public registration metadata and does not by itself prove who owns the domain.

## What has actually been checked live

Four independent examples published in the API maintainers' documentation passed
real HTTP calls and response parsing in this registry build:

| Platform | Public API documentation | Result |
| --- | --- | --- |
| Dev.to | https://developers.forem.com/api/v0 | Profile parsed and identifier matched |
| RubyGems | https://guides.rubygems.org/rubygems-org-api/ | Profile parsed and identifier matched |
| Hacker News | https://github.com/HackerNews/API | Profile parsed and identifier matched |
| Chess.com | https://www.chess.com/news/view/published-data-api | Profile parsed and identifier matched |

These examples are independent parser checks. They are **not** four accounts of
one person, a self-audit trace, or evaluation-cohort results. Other configured
adapters are not promoted to live-verified status by this report. HTML adapters
deliberately return unknown when a site only serves a generic shell, login page,
or metadata that cannot be bound to the requested account.

To repeat just those four read-only documentation checks after installation,
run from the extracted source folder:

```powershell
.\.venv\Scripts\python.exe scripts/check_registry_examples.py --live
```

The output defaults to `data/registry-example-check.json`. It records each result
and the actual network events. Without `--live`, the command refuses network use.

## Remaining acceptance work

At least 30 platform integrations still need current positive live verification,
including improving service-specific extraction wherever the conservative HTML
parser cannot establish a profile. Discord's existing adapter reads the operator's
OAuth-authorized account connections; public-server discovery is not implemented.
The registry's domain channel uses RDAP. The fresh-budget deep-dive UI, per-node
history and saved replay now work in offline engine/HTTP/browser verification.
Live self-audit proof and the verified-email challenge remain unfinished
requirements. No current report should label the overall product complete.

Self-only intake is enforced: new intake requires an ownership confirmation,
and older records require a separate explicit confirmation that the identity is
yours before a live request. Historical results remain readable. This does not
verify an email address; that is a separate unfinished code-delivery flow.

## Maintaining the registry

Each YAML entry declares routes, endpoint, asynchronous adapter, status classes,
authentication constraints, request spacing, and public-access basis. `legal_basis`
records the intended access scope; it is not a guarantee of legal permission.
New entries with an existing response shape use a shared adapter; a different
shape needs an adapter function in `registry_adapters.py`. Engine changes are not
required. Restart the local server after editing this registry. Use `safe_load`;
do not add executable YAML tags or credentials.

## Subsequent current-source canary checks

[Current positive check](CURRENT-POSITIVE-CHECK.json) records 21 PASS integrations
and X as BLOCKED-AUTH at the source/registry hashes in the report. No canary graph
or profile contents were retained. Thirty positive integrations have not been
shown. [Details](ADAPTER-AUTH-AND-SOURCE-FAMILIES.md).
