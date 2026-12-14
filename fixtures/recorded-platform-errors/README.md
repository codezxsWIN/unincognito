# Recorded platform error/access cases

These 20 cases contain 27 cached response receipts from the operator-authorized
self-audit run `p1-f86ee83da36b`, seeded only with the operator's own GitHub
profile. They contain no developer-canary profile responses and make no claims
that the operator owns accounts at the tested destinations.

Coverage is deliberately **negative/access handling**, not positive account
parsing: HTTP errors, empty API results, a Steam not-found XML document and a
PyPI client-challenge page. Do not add these cases to the live PASS count.

The exported bodies preserve the recorded response shape with IP literals
redacted. Eighteen IP literals were removed across the receipt copies. Only the
content-type header is retained; cookies and other response headers are omitted.
Each receipt includes its original decoded-body SHA-256 and the stored redacted
body SHA-256. The stored hash is the integrity value used during replay; it does
not claim byte equality to the complete original network response.

`manifest.json` enumerates exactly 20 distinct platforms. The tests load every
body into a real Transport cache and construct a second Transport. Eighteen
cases call the production profile adapters. The Medium case preserves the
original HTML profile URL and replays its access error through the transport;
it is not relabelled as a response from the new RSS endpoint. The Vimeo case exercises legacy
resource routing: the captured vanity-page 404 is not a Vimeo user API response
and must not enter the native user adapter. Bitbucket's legacy-slug 404 remains
unknown because the slug is not a unique user ID. Tests assert the applicable
state, source observation and body hash, with zero network attempts. Error/access cases must not
produce an account name, outgoing profile links or an identity claim.

PyPI's recorded response had HTTP 200 and an explicit `Client Challenge` title.
Its original transport state is retained as `ok`; replay must now reclassify it
as `blocked`, including when it comes from an existing cache. This is a regression
case, not a fabricated 403 response.

Run from the source directory:

```powershell
python -m unittest discover -s tests -p test_recorded_platform_errors.py -v
```
