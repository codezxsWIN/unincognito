# Connection and public-fact coverage audit

This table describes current capabilities and their proof limits. Recognizing a URL is not the same as successfully retrieving its private or rendered data.

| Source | Implemented | Current evidence |
|---|---|---|
| GitHub | Public user API, social-account fields, profile README, sourced ID/name/date, public links | Actual authorized self API responses, published LinkedIn connection, browser inspector and fresh installation |
| GitLab | Public user API, website/profile fields and sourced account facts | Automated adapter checks; new fact export not claimed live |
| Keybase | Public lookup and supported local signature verification | Positive/tamper automated checks; successful live proof retrieval not claimed |
| Discord | Owner OAuth identify/connections, stable IDs, verification flags, duplicate/unresolved records | Automated transport and graph checks; successful live owner retrieval unverified without configured OAuth |
| Mastodon-compatible | Matching public account lookup, fields, provider timestamps, account facts, public HTML fallback | Live organization API returned four verified field links; homepage fetched with actual reverse rel=me |
| Steam | Public Community XML, ID/vanity validation, summary links, public memberSince, HTML fallback | Public/private/mismatch automated checks; live documentation-example response restricted, no attributed facts |
| YouTube | Channel URL recognition, public HTML links and outbound redirects | Changed-alias multi-hop automated proof; prior live lead inaccessible; rendered channel data not claimed |
| Reddit | User URL aliases, public HTML links and outbound redirects | Changed-alias multi-hop automated proof; successful live connected-user retrieval not claimed |
| Spotify/Twitch | Profile URL recognition and public HTML/metadata transport | Parser/identity tests; dedicated authenticated platform APIs not implemented |
| Xbox | Owner-authorized batch profile enrichment from a provider-returned XUID; sourced current gamertag, original label preserved; ID-only graph nodes without guessed public URLs | Automated ID, transport, error and Discord-enrichment checks; successful live lookup unverified without configured XSTS authorization |
| Other Discord types | Provider-returned ID/name/verification preserved; unresolved when no reliable mapping | Duplicate/unresolved-ID automated tests |
| General public sites | rel=me, sameAs/ProfilePage graph references, focal-person attribution | Real HTTP profile metadata and site-wide-header attribution check, plus automated nested metadata tests |

Observed public link reciprocity and provider verification are labelled separately from human-identity support. The fixed scoring model and caps remain unchanged. Broader coverage, including successful credentialed/live checks where required, is still incomplete; no universal coverage or completed cohort claim is made.
