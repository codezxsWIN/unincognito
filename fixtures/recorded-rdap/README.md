# Reserved-domain RDAP receipt

`domain-example-org.json` contains the actual public HTTP 200 body for the
reserved documentation domain `example.org`, fetched on 17 November 2026.
The bootstrap request returned HTTP 302 to the Public Interest Registry RDAP
endpoint, which returned the stored body. The receipt records both URLs, the
redirect chain, HTTP status, timestamp and SHA-256 of the stored response body.

This is a protocol fixture, not a consenting subject's account or evidence that
the operator owns this domain. No person was graphed and no returned links were
followed. `test_recorded_rdap_domain.py` writes this receipt through the actual
transport cache and replays the dedicated domain parser offline, checking that
the receipt bytes stay unchanged. The synthetic contract cases are separately
labelled in `test_rdap_domain.py`.

This fixture is separate from the privacy-filtered **email-match** projection in
`recorded-email`; it does not test mailbox verification or the email channel.
