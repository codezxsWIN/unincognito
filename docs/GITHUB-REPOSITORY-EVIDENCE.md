# Public repository evidence

For a GitHub seed you supplied, or a GitHub profile you explicitly selected,
the engine reads its public original repositories through GitHub's REST API.
It considers the first 30 recently updated repository records and reads up to
three eligible READMEs. Forks, private and archived repositories are excluded.
Every repository must bind to the selected account's owner login and public URL.
The profile README is not requested a second time as a project README.

The public API inventory and fetched READMEs appear under **Public evidence**.
Each entry retains its API source URL, body hash, timestamp, public document URL
and a text quotation. The public HTML document page itself is not represented
as fetched: the content came through GitHub's API. Coverage is bounded and does
not establish that all repositories or account links were found.

Project references and credits remain documentary links. Only explicit
first-person labels such as `[My Medium](...)` or `My blog: https://...` become
account traversal proposals. A cited mentor or dependency does not become an
account belonging to the repository owner. Project text is not used to infer
the person's college, employer or other biographical context. Multiple READMEs
still share GitHub's source family during scoring.

README Base64 is decoded strictly, UTF-8 must be valid, and a returned Git blob
hash must match the decoded content. Files over 100 kB remain unparsed with an
explicit limit state. Invalid content does not become an empty successful page;
live parse failures retain the actual HTTP status and response hash in cache.

For seed-derived name searches, the query plan uses the observed handle, then
supplied employer and college before the broader city hint. Field insertion
order does not change that priority. All three context fields are planned,
followed by each pair of distinct context values. Identical hints and queries
are deduplicated. The run-wide limit of 14 searches and request/time budgets
still apply; the planner no longer drops the city at a separate three-query
cutoff. Search results remain proposals until corroborated or
selected; the additional documents do not prove human identity.

Contracts: [public user repositories](https://docs.github.com/en/rest/repos/repos#list-repositories-for-a-user)
and [repository README](https://docs.github.com/en/rest/repos/contents#get-a-repository-readme).
