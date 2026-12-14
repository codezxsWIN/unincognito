# Email-first channels

| Channel | Implemented observation | Current registration |
| --- | --- | --- |
| HIBP | Historical breach metadata for a verified mailbox with a production key; public vendor test accounts use the public test key | Unknown |
| Gravatar | Public JSON profile and published links, with public v3 fallback | Unknown; a public profile is observable |
| Public pages and commits | Exact email strings, quoted public content, outbound profile URLs and handle mentions | Unknown |
| Password-reset / timing probes | Not shipped; private registration enumeration is not implemented | Unknown |

No reset adapter was verified against registered and unregistered mailboxes, and
no claim is made that any listed site currently leaks registration. No recovery
emails are sent by email-first mode.

The per-site table retains missing-key, verification-required, blocked,
rate-limited, no-public-result, and budget/deferred outcomes. A HIBP 404 means no
publicly disclosable breach matches; a Gravatar 404 means no public profile was
returned. Neither establishes that an email has no account on a site.

The graph contains an explicit email seed, public pages, extracted handles and
candidate profiles. Expansion requires context or a recorded public email chain;
same-handle reuse alone does not bind an account. Observations are not confirmed
human identities.

Exports redact the seed email everywhere except its seed node. Event logs, HTTP
attempts, and receipt metadata use its SHA-256 token; raw fetched source bodies
remain local for evidence hashing and replay. Queries necessarily disclose their
search terms to the configured provider. API keys are excluded from output.

Sources: [HIBP API](https://haveibeenpwned.com/API/V3),
[Gravatar JSON](https://docs.gravatar.com/json/),
[Gravatar public API](https://docs.gravatar.com/rest-api/).
