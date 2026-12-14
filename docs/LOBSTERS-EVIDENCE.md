# Lobsters profile evidence

The registry now uses `https://lobste.rs/~HANDLE` for a public profile and
`https://lobste.rs/~HANDLE.json` for its structured response. The former
`/u/HANDLE` template is no longer generated or treated as a current account URL.
These routes come from Lobsters' [published route definitions](https://github.com/lobsters/lobsters/blob/main/config/routes.rb).

The dedicated adapter validates the returned username, creation timestamp and
typed public flags before recording a profile. It extracts the public about
text, homepage and optional GitHub/Mastodon usernames defined by the
[public user serializer](https://github.com/lobsters/lobsters/blob/main/app/models/user.rb).
The username syntax and case-insensitive lookup follow the published
[username concern](https://github.com/lobsters/lobsters/blob/main/app/models/concerns/username_attribute.rb)
and [user controller](https://github.com/lobsters/lobsters/blob/main/app/controllers/users_controller.rb).

A published GitHub username produces a direct account reference with the exact
field in its quote. Homepage fields remain explicit profile links. Ordinary
biography citations remain unverified outbound links. Inviter names do not
become identity connections. A bare Mastodon username stays unresolved because
the public response omits its server; a fully qualified account can retain its
explicit server. No default Mastodon instance is invented.

The adapter uses the normal robots check. The current live protocol check was
refused by `robots.txt`, so **live positive parsing is not established**. The
positive contract tests are synthetic and are labelled accordingly. HTTP 403
and 429 retain their access/rate-limit states. Unvalidated 404/410 responses
remain unresolved, rather than declaring an account absent.

Profile and JSON receipts share one scoring source. Case and tracking variants
of a recognized profile deduplicate; article, API and retired-route URLs remain
outside that account-only normalization rule. Source quotes, retrieval times
and response hashes are retained through the normal evidence path.
