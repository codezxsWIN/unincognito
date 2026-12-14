# Recorded Stack Exchange API diagnostic errors

Both files were captured from the API's documented `/errors/{id}` diagnostic
route on 2026-11-17. They preserve the actual HTTP 400 response body, timestamp,
content type and body SHA-256. They contain no user/profile records.

- `diagnostic-502.json`: `throttle_violation`, hash
  `1755c96ee068c479426da7ebf3aa6a9b286cd9a53843bd04de5f39df43d7e12a`.
- `diagnostic-503.json`: `temporarily_unavailable`, hash
  `f0d50a91b071269f00114b8c5d50938fc5389d0f67ab879c88eb263f6016d543`.

These are real responses from the vendor's diagnostic simulations. They are not
captured quota exhaustion, service outages, profile responses or positive
account acceptance. They do not add 429s or failures to an investigation log.

The replay tests use the original diagnostic URL without rebinding it to a user
endpoint. They exercise the same production error-envelope parser used by both
profile adapters, with actual cache write/replay, unchanged hashes and HTTP
statuses, no network requests and no renewed cooldown during offline replay.

[Vendor error contract](https://api.stackexchange.com/docs/error-handling).
