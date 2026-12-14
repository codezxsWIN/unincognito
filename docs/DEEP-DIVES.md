# Deep dives: ownership, budgets, streaming and replay

Select a discovered profile in a saved investigation. Tick the graph control or
**This profile is mine — deep dive** in its inspector. This is an explicit
confirmation about that profile; it is not a confidence score and does not prove
anything about other accounts using the same handle.

## Fresh budget, preserved evidence

A deep dive creates its own saved run. It restores the source graph without
changing the source investigation and starts with 150 fresh HTTP attempts, 45
additional profile slots, four additional hops and a fresh active-time window.
The CLI permits a request budget from 1 to 200. Actual profile fetching can reuse
integrity-checked cached receipts. Cache replays remain labelled and do not count
as new HTTP attempts.

The graph keeps its original subject in the center. Hop numbers remain measured
from that subject, so a profile first found at hop four can lead to a hop-five
profile during its deep dive. Increasing the traversal allowance does not remove
the scorer's hop decay or boost confidence from the operator's tick.

The selected node is re-inspected. Its own published links, public profile
content, cryptographic proofs, public commit metadata and domain metadata can
produce new leads. Every reusable handle goes through the full registry within
the fresh run budget. Service IDs do not become invented usernames. Weak
handle-only discoveries wait for their own explicit selection before expansion.
Live email-address lookups remain disabled pending the separate delivered-code
verification feature; a public email is not verified ownership.

## Results arrive while other probes are still running

The server returns an asynchronous job ID. The browser polls committed snapshots
of that same job and redraws the existing graph. Handle probes run with bounded
concurrency and publish completed account observations without waiting for the
slowest platform. Blocked, throttled and ambiguous outcomes remain in Platform
coverage. A failed speculative probe does not consume a profile slot.

Rarity credit is evaluated after the whole applicable probe window returns. An
unresolved alternative prevents a scarcity claim: one visible account plus many
blocked services does not establish that a handle is rare. Any rarity credit is
bounded to that observation window, not the entire Internet.

## Discovery and expansion ledgers

Every expansion stores:

- The exact source run and its snapshot hash.
- The incoming evidence that explained why its selected seed was in that graph.
- New evidence edges, quotations, sources, confidence arithmetic and profile facts.
- Its own probe records and request-event ledger, separated from carried history.
- Start/completion state, fresh budget, actual requests and discovered profiles.

The inspector labels these **Why this node is here** and **What this deep dive
found**. JSON and Markdown exports include the separate ledgers. An unchanged
cached observation is not counted as newly discovered evidence.

## Per-node history and replay

Deep-dive summaries are indexed by subject and seed profile in the local SQLite
store, including separate branches from an older graph. The inspector loads that
history even when viewing the original snapshot. The original graph's tick badge
reflects that snapshot; its inspector can show later expansions from the same
profile. A green badge indicates an expansion record, not verified identity or a
successful response from every platform.

**Replay saved expansion** retrieves the saved graph and ledgers. It does not
launch an engine or call an external platform. Re-running an expansion is a
separate explicit tick/CLI action with another fresh budget. Preserve your data
directory and receipt cache together when backing up your audit.

An interrupted server marks its last committed expansion as interrupted. Restart
keeps its partial evidence and starts from the selected profile, with a new
budget; it does not silently revert to a name search. The old run and history
entry remain available.

## Verification and limits of the claim

Engine and actual local-HTTP tests verify missing ownership refusal, foreign URL
rejection, role/consent binding, fresh budgets beyond an old hop limit, unchanged
confidence on selection, incremental graph updates before a delayed probe returns,
independent branches, replay, process interruption and profile-based restart.
The CLI test runs and exports a complete offline expansion through the real
parsers. Browser verification uses an explicitly labelled synthetic offline
student/profile fixture and checks the tick, partial results, per-node history,
source quotations and replay after reload.

These are software-path proofs. They are not the required current-build live
self-audit trace, a claim of 30 live-verified integrations, an email study or
cohort results. Those acceptance requirements remain separately unfinished.
