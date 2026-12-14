# ORCID public person adapter

An explicit ORCID profile URL routes to a dedicated asynchronous request to
`https://pub.orcid.org/v3.0/{id}/person`, requesting JSON through the shared
transport. The ID checksum is checked before requesting. The returned person
path must match the requested ID, and a redirect is not accepted as that record.
The uppercase `X` checksum character is preserved. Profile and API evidence for
the same ID share one scoring source, including IDs ending in `X`; they cannot
increase confidence merely by appearing in both HTML and JSON.

The parser retains public given, family and credit names, biography, and public
researcher URLs with source quotes and response hashes. Researcher URLs are
published references, not proof that their destinations belong to the same
person. Private or limited-visibility fields are excluded. It does not extract
emails, infer IDs from names, or substitute usernames for ORCID IDs.

403 and 429 retain their access/rate-limit states. 404 and 410 remain unresolved
because an unavailable public API record does not prove account absence.

The parser tests use explicitly synthetic cache receipts based on ORCID's
published schema. A live metadata-only request to the sandbox ID in that schema
sample returned 404 on 2026-11-23. This establishes a real request and unresolved
error handling, **not positive live acceptance**. The registry keeps its
identifier-required acceptance status; no production profile or new account
discovery is claimed.

Primary references:

- [ORCID record-reading API tutorial](https://info.orcid.org/documentation/api-tutorials/api-tutorial-read-data-on-a-record/)
- [Official v3 schema example](https://github.com/ORCID/orcid-model/blob/master/src/main/resources/record_3.0/samples/read_samples/record-full-3.0.json)
- [ORCID identifier and checksum specification](https://support.orcid.org/hc/en-us/articles/360006897674-Structure-of-the-ORCID-Identifier)
