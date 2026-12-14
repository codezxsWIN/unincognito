# Thesis and falsification

I am building unincognito to test whether public evidence chains can recover accounts whose handles do not resemble a person's name. I will start with a consenting adult's name and contextual information, search the live web, then follow cross-links, reused handles, public commit-author emails, identity proofs, and personal domains. Every proposed join must retain its source and explain its uncertainty.

My claim is that chaining recovers non-obvious accounts beyond name-only discovery without producing unsupported high-confidence identifications. It would be undermined if removing chaining does not reduce non-obvious recovery, if ordinary handle collisions become confirmed identities, or if the system cannot distinguish inaccessible pages from absent accounts.

Three risky assumptions, to check in week one:

1. Public evidence is available: enroll consenting adults locally, attempt bounded scans, and count source-backed second-account discoveries. No discoveries means revisiting the feasibility claim.
2. Corroboration separates identity from coincidence: include common handles, copied bios, misleading outbound links, and unrelated same-name profiles. Any false high-confidence match requires case analysis and a scorer revision evaluated on held-out subjects.
3. Endpoints are usable: record successful, blocked, throttled, malformed, and empty responses, replay them offline, and report coverage by endpoint. Do not call a blocked service an absent account.

The real volunteer cohort and consent documents remain with the student. Synthetic integration tests establish software behavior, not real-world accuracy. A real chain and real cohort metrics cannot be claimed before that local study runs.
