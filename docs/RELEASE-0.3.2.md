# Connected-profile discovery, 0.3.2

model.canonical/identity now recognize Reddit user aliases and account tabs and YouTube handles/channel profiles, retaining case-sensitive channel IDs. Communities, comments and videos remain content, not account identities. Account tabs deduplicate into the same scoring source family.

providers.ProfileHTML decodes published YouTube/Reddit outbound wrappers, preserving the raw anchor quotation and rel=me ownership designation. An ordinary link is never promoted into an ownership claim. Fetches continue through the existing public HTTP transport, consent checks and pacing. No authenticated Reddit/YouTube API or JavaScript rendering is claimed.

engine.add follows these known public account destinations and excludes content URLs. async_probe_handle does not treat YouTube channel IDs or legacy routes as transferable usernames. async_seed no longer issues the platform-specific Wattpad query; discovery starts broadly, then follows evidence.

Verification: 80 Python tests and six UI assertions pass, including an explicitly offline three-hop personal site → GitHub → YouTube → Reddit chain with different aliases, redirect quotation preservation, ordinary-link uncertainty, tab deduplication and content exclusion. The evaluator's synthetic replay remains complete. Live access limitations must be read from actual live artifacts; the offline chain is not a discovered personal account chain.

Sources: [YouTube profile links](https://support.google.com/youtubecreatorstudio/answer/2657964?co=GENIE.Platform%3DDesktop&hl=en), [Reddit profile social links](https://support.reddithelp.com/hc/en-us/articles/360043471231-How-do-I-update-my-profile-settings).

Live self-seed runtime check: 25 actual HTTP attempts (bounded run), 40 candidate nodes, one recorded GitHub → LinkedIn crosslink and an inaccessible YouTube lead. No live Reddit identity/connection was established. Private local run artifacts are kept outside the source ZIP.
