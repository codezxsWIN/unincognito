# Recorded email-source protocol cases

These are recorded public-source responses, separate from synthetic examples.
None of these cases proves real SMTP delivery, mailbox control, site registration,
or positive account discovery.

| Fixture | Recorded input and response | Test scope |
| --- | --- | --- |
| `keyserver-no-result.json` | Authorized public email protocol canary, exact keys.openpgp.org lookup, HTTP 404, 2026-11-16T16:26:55.744222+00:00. The 47-byte no-result body is retained verbatim; its SHA-256 is stored in the record. | `test_recorded_keyserver.py`: actual cache write/replay and production parser, no wire request during replay. No ownership grant, UID data, or graph. |
| `rdap-example-org.projection.json` | Reserved example.org domain, public RDAP response, 2026-11-15T21:27:00.642963+00:00. Only the empty exact-email-match projection is retained; unrelated contacts were discarded. | Recorded case in `test_email_audits.py`: privacy projection and persistence. The raw-response hash and projection hash have distinct meanings. |
| `gravatar-no-public-profile.json` | Authorized public email protocol canary, SHA-256 profile endpoint, HTTP 404, 2026-11-17T06:13:24.001883+00:00. The actual `Profile not found` JSON body is retained with its response hash; no profile values were returned or stored. | `test_recorded_gravatar_email.py`: actual cache write/replay and production parser; no graph, mailbox grant, email delivery or wire request during replay. The result describes public-profile visibility, not account registration. |

Three recorded email-source cases are shipped against the target of ten. Remaining
channels do not gain recorded-fixture acceptance from synthetic network tests.
Positive PGP UID parsing remains synthetic test coverage.
