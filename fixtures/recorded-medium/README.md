# Recorded Medium feed response

`own-seed-candidate-feed.json` preserves the actual public HTTP 200 RSS response
retrieved by the operator-authorized GitHub-seed run `p1-9b7b4ab3b27b` on
17 November 2026. The engine probed the exact seed handle `akshaydamle` at
Medium's documented feed endpoint. The response contains a bound profile
channel and zero article entries.

The Medium account is an **unconfirmed candidate**, not an operator-confirmed
owned account. This recording proves the response shape and parser path; it
does not prove cross-platform identity. It contains no developer-canary
response, and exporting it made no additional network requests.

The receipt retains the original URL, HTTP status, retrieval time, response
body and body SHA-256. `test_recorded_medium.py` stores it through the actual
Transport cache and replays the native adapter offline, checking source fields,
zero article entries and immutable receipt bytes. Synthetic malformed and
populated-feed contracts remain separately labelled in `test_medium_rss.py`.

The older HTML 403 in `recorded-platform-errors/medium.json` remains a legacy
HTML-endpoint access case. It is not relabelled as a feed response.
