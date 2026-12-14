# Public provider verification and reciprocal links, 0.5.0

providers.async_federated_profile validates a Mastodon-compatible lookup response against the supplied profile, extracts the public bio/field links and retains account ID, raw field quote and verified_at metadata. model.identity recognizes candidate federated URL shapes without a fixed instance database. Incompatible, restricted or mismatched APIs remain visible with public HTML fallback. engine.add excludes federated status URLs from account nodes.

connections.audit_connections reports reciprocal published links only when both directions are already present in the run, preserving each source hash/date/quote. It does not modify scoring arithmetic or count cycles as extra support. The UI shows provider timestamps and reverse-link evidence. engine connection records prefer verified field metadata when duplicate links also have weaker observations.

Live evidence: one successful public API request to Mastodon's organization account returned four provider-verified fields (homepage, source, blog, sponsors). Two more HTTP attempts (robots + homepage) observed a rel=me backlink from joinmastodon.org to the source account. This is an organization adapter verification and not a fabricated human identity/consent/cohort run. A provider's historical timestamp is distinguished from a current reverse-link observation.

Tests: 106 Python tests and six UI assertions pass. Regression coverage includes matching/foreign accounts, malformed URLs, nonnumeric stable IDs, verified/missing/null/future/ambiguous timestamps, API-denial fallback, graph propagation, support caps and reciprocal-link source preservation. Existing synthetic evaluator replay is complete. Clean installation is recorded in CLEAN-INSTALL.json.

References: [Mastodon account lookup](https://docs.joinmastodon.org/methods/accounts/#lookup), [profile field semantics](https://docs.joinmastodon.org/entities/Profile/), [official organization account documentation](https://docs.joinmastodon.org/entities/Instance/).
