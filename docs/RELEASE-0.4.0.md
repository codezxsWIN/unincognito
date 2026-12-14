# Published connection records, 0.4.0

Objective: find connected accounts from actual published account relationships like the reference Connections panel, preserving identifiers and evidence instead of assuming 100% human identity.

- engine.add_page_links / async_inspect / result: collect published ownership claims and structured provider records, preserve edge metadata and expose records in JSON. Aliases can differ at each hop. Unresolved identifiers remain records rather than invented account nodes.
- connections.discord_connections: parse public active Discord connection records, distinguish provider verification, map supported IDs/names to actual profile URL forms, deduplicate by service+ID and retain unresolved IDs.
- providers.async_discord_profile: real async owner-OAuth calls, owner-ID validation, no arbitrary-user endpoint. Public links remain supported without OAuth.
- net.async_get: endpoint-scoped Discord bearer header, live cache bypass and redirect refusal. Receipt caches are partitioned by source account; headers are excluded from receipts.
- model.identity: recognize Discord profiles, Steam, Spotify users and Twitch channels; nonprofile known-service paths are excluded by engine.add.
- static/app.js and index.html: Connections tab shows source, reference, provider flag, quote, destination or unresolved state. proof_report exports these same records.

Verification: 88 Python tests and six UI assertions pass. New tests cover same-name/different-ID records, duplicate IDs, hidden/revoked exclusions, ID-based destination construction, owner mismatch, source hashes, offline graph propagation, no 100% score, missing token, credential handling and authenticated redirect refusal. Successful live Discord retrieval remains unverified without an OAuth access token. No claims about the screenshot owner's accounts are made.

[Discord connections and visibility](https://docs.discord.com/developers/resources/user#connection-object), [OAuth scopes](https://docs.discord.com/developers/topics/oauth2#shared-resources-oauth2-scopes).

Live self-seed run: 15 actual new HTTP attempts plus existing receipts, with an explicit GitHub social_accounts → LinkedIn connection record. Its original source quote, URL, fetched timestamp and response hash were displayed in the browser Connections tab. The LinkedIn destination remains inaccessible; this is source-connection proof, not a confirmed human identity or successful live Discord retrieval.
