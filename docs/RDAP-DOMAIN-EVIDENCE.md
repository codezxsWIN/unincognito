# Reading domain registration evidence

The `whois` registry route uses `rdap_domain`, a dedicated asynchronous adapter
for the [RDAP domain object contract](https://www.rfc-editor.org/rfc/rfc9083.html#section-5.3).
Supply an actual RDAP domain URL such as `https://rdap.org/domain/YOUR_DOMAIN`;
the engine does not turn a person's username into a guessed domain.

The adapter requests the configured endpoint and follows the normal bounded
HTTP redirect policy. It requires `objectClassName: domain` and an `ldhName`
matching the requested domain, ignoring DNS case and the returned root dot.
ASCII punycode domains are supported. A mismatched object stays unresolved.

The evidence quote includes the returned domain, optional registry handle,
registration statuses and event actions with their actual RFC3339 timestamps.
Every fact retains the source URL, response hash and retrieval time. Invalid
JSON, malformed lists and invalid dates produce explicit parser errors. HTTP
403 and 429 retain their access and rate-limit states. Only a typed HTTP 404
RDAP error means that this lookup returned no accessible domain object; it does
not establish that the domain is available to register. HTTP 410 and untyped
404 responses remain unresolved.

The adapter does not turn registry help links, nameserver records or contact
entities into personal account connections. Registration metadata does not
prove that the audited person owns the domain. The separate owned-domain email
channel has its own mailbox verification and matching rules.

The shipped [reserved-domain receipt](../fixtures/recorded-rdap/README.md)
exercises the real parser through the offline transport. It proves this domain
protocol path, not acceptance of an unrelated developer username or an
operator-owned domain.
