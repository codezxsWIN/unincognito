# Medium profile and article evidence

Medium's dedicated adapter reads the [documented public profile RSS feed](https://help.medium.com/hc/en-us/articles/214874118-Using-RSS-feeds-of-profiles-publications-and-topics)
at `https://medium.com/feed/@HANDLE`. It uses the normal robots check, rate
limits, bounded redirects and response cache. It does not require a new account
or token, and it does not use an alternate browser identity.

The parser requires a single RSS channel, an author-labelled channel title,
a matching public profile link, a matching feed self-link and a matching final
feed URL. The observed `/@HANDLE/feed` self-link form and the documented
`HANDLE.medium.com/feed` form are also recognized. The returned title,
description, profile link, self-link and build date form the profile quote.
Facts retain the retrieval timestamp, response SHA-256 and feed URL.

The **Public evidence** panel can also show article metadata already present
in a fetched candidate's feed: title, article URL, and author/publication date
when returned. It records the feed as the observation source and explicitly
marks the article body as unfetched. Existing article-body receipts are kept,
with the feed added as another published reference.

Article references do not become account nodes, and article topics do not
become biographical matches. The parser ignores article bodies, platform
webmaster addresses and hub links when proposing account connections or email
pivots. It inspects at most 20 article entries, deduplicates article URLs, and
retains the original provider URL in the evidence quote. The feed is a bounded
view of recent publications, not a full publication history.

HTTP 403 and 429 remain access and rate-limit outcomes. A feed returning HTTP
404 or 410 stays unresolved because a missing feed does not prove that the
profile is absent. Invalid XML and XML entity/document declarations produce
explicit errors. A generic feed or a feed for another author is not accepted.

`tests/test_medium_rss.py` contains labelled synthetic parser and engine
contracts. Live developer-canary checks retain endpoints, statuses, timestamps,
hashes and field-presence/count metadata; they do not retain profile bodies,
graph those canaries or establish operator ownership of those accounts.

The separate [recorded own-seed candidate feed](../fixtures/recorded-medium/README.md)
contains a real HTTP 200 with zero article entries. Its parser replay is not
cross-platform ownership confirmation. The synthetic evaluator's new feed
receipts are explicitly synthetic; neither source is substituted for live calls.
