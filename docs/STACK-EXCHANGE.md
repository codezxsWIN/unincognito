# Stack Overflow and Stack Exchange profiles

Enter an owned public profile URL in the search form. For example, use the
Stack Overflow URL copied from your profile, including its numeric user ID;
the trailing display-name slug is optional. The engine reads the public
Stack Exchange API instead of parsing the profile website's HTML.

Stack Overflow site user IDs and Stack Exchange network account IDs are
different identifiers. The adapter only links a network account when the API
publishes its `account_id`. Network associations use each returned site's
`site_url` and `user_id`; a number from one site is never reused on another site.
These associations describe platform accounts, not verified human identity.
Responses from both adapters share the API source family during scoring.

The network association endpoint supplies account IDs and site metadata, without
a personal display-name field. Its visible `Stack Exchange account …` label is
an ID label. Protocol reports explicitly distinguish it from an extracted name.
At most 100 associated accounts are retained from the requested page. If the
API says another page exists, coverage remains incomplete.

Public API reads do not require an API key. HTTP access restrictions, API errors,
quota failures and empty result lists remain separate from account absence.
The API's method errors arrive as HTTP 400 with typed error fields. Throttling,
maintenance, access errors and invalid requests are classified from those fields
while preserving the actual HTTP status; a missing API method does not establish
that an account is missing.
A provider `backoff` value is saved across runs; replaying an old receipt does
not restart that wait. Native profile routes accept numeric IDs. The protocol
checker can additionally use the API's documented single-username lookup for
an authorized developer canary, taking the numeric profile URL from the response.
It does not invent a public `/users/{username}` URL.

Protocol canaries retain endpoints, statuses, timestamps, field-presence flags
and hashes. Returned profile data and associated links are neither saved nor
followed. Same-provider numeric IDs used during verification exist only in
memory, apart from IDs necessarily present in the logged request URLs.

Contracts: [site users](https://api.stackexchange.com/docs/users-by-ids),
[network associations](https://api.stackexchange.com/docs/associated-users),
[throttling](https://api.stackexchange.com/docs/throttle).

Two recorded fixtures in `fixtures/recorded-stack-api` use the vendor's documented
error simulations. They verify HTTP 400 error parsing and persistence; they do
not represent genuine quota incidents, outages, or positive account acceptance.
