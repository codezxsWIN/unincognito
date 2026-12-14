# Adapter, authentication and source-family changes

## Discord owner authorization

Discord now declares `auth_required: oauth2_user_token`, with
`DISCORD_OAUTH_TOKEN` and the `identify` and `connections` scopes. The adapter
checks `/api/v10/users/@me` against the supplied owner ID before fetching
`/users/@me/connections`. Missing or invalid tokens record `BLOCKED-AUTH` before
DNS or HTTP. Authenticated redirects are refused. Offline replay keeps the
owner-ID check without requiring a live token.

A bot token cannot authorize this owner-connections flow. The backlog's proposed
`bot_token` label was corrected to match [Discord's OAuth2 scope contract](https://github.com/discord/discord-api-docs/blob/main/developers/topics/oauth2.mdx).
Positive authorization and redirect tests use synthetic responses; no live owner
OAuth token was available.

## Registry adapters

The registry no longer references `legacy_profile`, and that function has been
removed. GitHub, GitLab, Keybase, Steam and Discord each have a direct async
adapter in `registry_adapters.py`. Each function performs its HTTP request and
parses its own response. `Providers` retains compatibility methods for callers
of the older Steam/Discord methods; these are not registry adapter functions.
The old central API if/else parser has been removed. Generic public HTML reading
is now `_async_html_profile` and does not dispatch platform APIs.

This does not mean every platform has a dedicated parser. Shared JSON and HTML
adapters remain. Mastodon now has its own HTTP request and parser.
P3's wider per-platform requirement is therefore partial.

Dev.to, Hacker News, Chess.com, RubyGems, Bluesky and Gravatar now also use direct
API adapters. Their endpoint, identifier binding, field extraction and quotation
are code in each function, rather than generic JSON field mappings in YAML.
The unused parsing mappings were removed from those six entries; Bluesky's
handle suffix remains a routing rule. There are 29 platform-specific functions
with their own HTTP calls. WHOIS still uses generic JSON parsing and 25 entries
share public HTML parsing. The shared structured Person adapter has been removed.

Hacker News preserves case-sensitive user IDs and parses links from the bound
user's HTML about field. Dev.to extracts published website and social-handle
fields. Chess.com accepts a published self-reference only when its player URL
matches the returned username. RubyGems contact fields do not bypass the mailbox
verification gate. Bluesky separates its published website field from URLs in
description text. Gravatar accepts explicit profile-slug binding and only visible
linked-account entries; hidden entries are not added to the graph.

The six direct functions passed real HTTP protocol checks. Positive/ambiguity
unit tests are labelled synthetic, and recorded negative/access tests continue
to replay through the production paths. Sources: [Forem API](https://developers.forem.com/api/v1),
[Hacker News API](https://github.com/HackerNews/API),
[Chess.com PubAPI](https://support.chess.com/en/articles/9650547-what-is-the-pubapi-and-how-do-i-use-it),
[RubyGems API](https://guides.rubygems.org/rubygems-org-api/),
[Bluesky lexicon](https://github.com/bluesky-social/atproto/blob/main/lexicons/app/bsky/actor/defs.json),
and [Gravatar profiles](https://docs.gravatar.com/sdk/profiles/).

Substack and Behance each accept a single Person explicitly bound to the
requested platform account. About.me requires a bound ProfilePage with a Person
mainEntity and rejects contradictory local account URLs. Each has its own HTTP
call, field selection and evidence quotation. They share the HTML tokenizer and
declared-link normalization, not an adapter dispatcher. Unbound publishers,
article authors, duplicate people and redirects to another account remain
unresolved. Kaggle checks its published username, profile type and
account URL; its observed competitions tab is accepted. Dribbble checks its
canonical account URL and profile-type metadata, including the observed
collections route. Neither adapter treats platform navigation as personal links.

## SoundCloud, Wattpad and Mastodon

SoundCloud parses only the public page's matching `user` hydration record. It
requires the requested permalink, matching profile URL, user kind and positive
integer ID. It ignores recommendations, tracks, visitor geoip, API-client data
and date-of-birth fields. No JavaScript is executed and no client credentials
are extracted or used. This is public-page parsing, not acceptance of the
[authenticated SoundCloud API](https://developers.soundcloud.com/docs/api/guide).

Wattpad requires one rendered profile panel with a profile name and matching
canonical account URL. A title alone and the global `wattpad.user` visitor
object are not accepted as a focal profile. Only profile/about text is used;
navigation and other users are excluded.

Mastodon's registry adapter now performs its own account lookup, binding checks,
field extraction, timestamp validation and source quotation. The generic
federated compatibility method delegates to that parser. Access denials and
rate limits are retained without HTML fallback. Unknown servers can still use
public HTML if the lookup route returns 404/410; registered Mastodon servers
retain their native API result. Provider verification timestamps remain distinct
from an observed reciprocal link and from human-identity probability. See the
[Mastodon account API](https://docs.joinmastodon.org/methods/accounts/).

## Hashnode public GraphQL

Hashnode uses a fixed public `user(username:)` query at `gql-beta.hashnode.com`.
Only public profile fields and explicit social links are requested. No PAT,
`me` query, email field or mutation is used. The parser requires a matching
username and nonempty user ID, rejects deactivated users, and refuses partial
data when GraphQL errors are present. Provider errors retain the actual HTTP
status; GraphQL authentication/rate errors carried in HTTP 200 do not become
fake HTTP 401/429 receipts. The POST body hash partitions cache entries by the
actual query and variables. A semantic rate error starts a conservative
30-second fallback cooldown shared by processes using the same cache. Local
cooldown refusals have status 0 and do not replace the real HTTP-200 receipt.
Live parser error classifications are saved after parsing, so a generic page or
semantic error cannot remain a cached success. Replay never rewrites offline
receipt files. Sources: Hashnode's
[public-read contract](https://github.com/Hashnode/gql-skill/blob/main/skills/gql-api/SKILL.md)
and [schema](https://github.com/Hashnode/gql-skill/blob/main/skills/gql-api/references/schema.graphql).

## Docker Hub and Twitch native user APIs

Docker Hub fetches `/v2/users/{username}/`, requires the requested username and
`type: User`, and quotes the actual public profile fields. Organization namespaces
are unresolved. `gravatar_email` is excluded from extracted fields, facts and
links. The public JSON response shape passed authorized protocol canary checks;
see the [Docker user schema](https://docs.docker.com/reference/api/hub/latest/schemas/user/).

Twitch uses `/helix/users?login={login}` with an existing `TWITCH_ACCESS_TOKEN`
and matching `TWITCH_CLIENT_ID`. Both are checked before DNS, including when a
live cache contains an earlier success. Headers are attached only to the fixed
single-login endpoint and authenticated redirects are refused. There is no HTML
fallback. A positive response requires one matching login and a numeric user ID;
an empty array is unresolved because deleted/suspended users are also omitted.
Email and deprecated view-count fields are not extracted. Parsing and auth tests
are synthetic; live authenticated acceptance is unavailable. See the
[Twitch Get Users contract](https://dev.twitch.tv/docs/api/reference/users#get-users).

## Telegram previews and Bandcamp storefronts

Telegram's dedicated public-page adapter requires a title, an exact `@username`
preview field and consistent app deep links bound to the requested username.
It rejects generic contact placeholders, mismatched or duplicate binding fields
and redirects to another account. Channel/group previews remain unresolved.
Only description URLs become weak outgoing observations; platform navigation is
excluded. A readable username preview does not establish a person's identity.
The binding follows [Telegram's public username link syntax](https://core.telegram.org/api/links#public-username-links).

Bandcamp's dedicated HTML adapter requires matching storefront URLs and actual
Open Graph title metadata. A redirect to `/signup?new_domain=<requested-slug>`
stays unknown with an explicit explanation and no extracted profile. It does
not imply absence of a fan account, which uses a separate namespace. All five
authorized developer canaries produced signup redirects; positive storefront
parsing has synthetic tests only. The [official API](https://bandcamp.com/developer)
requires OAuth credentials and serves account/partner operations; this adapter
uses public storefront HTML and does not claim authenticated API acceptance.

## Bitbucket and Vimeo stable user identifiers

Bitbucket's user adapter uses `/2.0/users/{selected_user}` with a UUID or
Atlassian account ID and checks that the returned object is a user with that
same identifier. Nickname API inputs are refused locally. Legacy public slugs
remain unresolved page observations even on 404; nicknames are not unique.
The current identifier contract is documented by
[Atlassian](https://developer.atlassian.com/cloud/bitbucket/bitbucket-api-changes-gdpr/).

Vimeo's adapter uses `/users/{user_id}` with sparse public fields and checks the
returned `/users/{user_id}` URI. Video IDs and arbitrary vanity slugs are not
accepted as user IDs. `VIMEO_ACCESS_TOKEN` is required before DNS or HTTP, even
when a live cache contains a previous success. Only the fixed user API endpoint
receives the token; authenticated redirects are refused. See
[Vimeo authentication](https://developer.vimeo.com/api/authentication).

Both adapters have labelled synthetic parsing, error and authentication tests.
Neither has a positive live stable-ID acceptance record. Reclassifying invalid
username probes as identifier restrictions does not increase the live PASS count.

## X authentication

X uses `x_profile`, with `auth_required: bearer_token`. The endpoint is
`https://api.x.com/2/users/by/username/{handle}` with public profile fields.
There is no X HTML fallback. The official contract is documented at
https://docs.x.com/x-api/users/lookup/introduction.

An absent/invalid `X_BEARER_TOKEN` in live mode produces `BLOCKED-AUTH` locally,
with status 0 and no HTTP attempt. This is a configuration refusal, not an API
response or evidence about whether an account exists. The header is attached
only to the exact X user-lookup endpoint; authenticated redirects are refused.
The code does not acquire tokens or create accounts. No token was obtained or
paid for in this session.

To use an already-owned key, configure `X_BEARER_TOKEN` in the local environment
of the server process. Do not paste it into chat or put it in the source ZIP.
Without a key, other public profile integrations still run, while X records its
access limitation. Offline receipt replay can parse a saved API response without
making a new request. Synthetic unit responses do not prove a live token path.

## Source families

The old last-two-label heuristic has been replaced with tldextract 5.4.0 and its
bundled Public Suffix List snapshot. Remote list fetching and the user cache are
disabled explicitly. The score calculation therefore makes no DNS/HTTP request
and uses the dependency version pinned in `requirements-lock.txt`.

Required checks:

| Pair | Same family? |
| --- | --- |
| foo.co.uk / bar.co.uk | No |
| www.example.com / api.example.com | Yes |
| github.com / gist.github.com | Yes |
| example.co.jp / example.jp | No |

Private suffixes are enabled, so separate github.io tenants remain separate.
Existing account-specific families, such as GitHub user/API projections, are
preserved; distinct GitHub accounts are not collapsed into one account family.
Unknown suffixes preserve the full host instead of guessing a registrable domain.

Mastodon account families preserve the instance host. The same handle on
`mastodon.social` and `mastodon.online` is two sources; each instance's account
lookup response groups with its own profile. Tests cover both distinctions.

The bundled list is an offline snapshot rather than a claim of permanently
current suffix rules. Updating the pinned library requires rerunning the family
tests. The library's configuration and snapshot behavior are documented at
https://pypi.org/project/tldextract/.
