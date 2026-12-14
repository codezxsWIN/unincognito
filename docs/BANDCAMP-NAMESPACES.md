# Bandcamp fan pages and artist storefronts

Bandcamp documents two different public URL namespaces:

- Fan page: `https://bandcamp.com/HANDLE`
- Artist/label storefront: `https://HANDLE.bandcamp.com/`

They belong to one platform in the registry. The engine proposes both applicable
routes during handle probes, with the fan URL first. Each URL has its own probe
receipt and namespace label. A matching slug does not establish that a fan page
and artist storefront belong to the same account or person. Their scoring
source families remain separate.

The fan parser requires a single `pagedata` JSON container with a positive
integer fan ID, matching username, matching self URL, matching canonical
metadata and a matching resolved fan-page URL. Its evidence quote selects the
returned name, bio, location, website and self URL; it does not build a graph
from collections, followed artists, other fans or favourite genres.

Bandcamp permits the fan website field to contain a favourite site, so that
field and ordinary bio URLs are unverified outbound references. They do not
establish ownership of the linked destination. Quotes retain the actual field
values, source URL, response hash and retrieval time.

The artist parser still requires storefront-bound metadata. A redirect to the
artist signup page remains unresolved and does not establish fan-account
absence. Artist positive contracts are synthetic; the recorded live positive
acceptance is for a fan page. Access errors and rate limits keep their normal
states, with no alternate identity or bot-check bypass.

The live acceptance script checks both namespaces without following returned
profile links or retaining developer-canary values. Bandcamp contributes at
most one PASS to the platform count. The namespace and actual URL are retained
in each trial, so fan acceptance is distinguishable from artist acceptance.

Sources: [Bandcamp username and URL formats](https://get.bandcamp.help/en/articles/15263318-how-do-i-change-my-username),
[fan-page fields](https://get.bandcamp.help/en/articles/15263087-how-do-i-edit-my-fan-page),
and [separate fan and artist accounts](https://get.bandcamp.help/en/articles/15263301-i-already-have-a-fan-account-can-i-create-an-artist-account).
