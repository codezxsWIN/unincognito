# Email evidence channels

| Channel | Included in this change | Meaning |
| --- | --- | --- |
| HIBP account API | Yes, for a code-verified mailbox | Historical breach metadata; current registration remains unknown. |
| Gravatar public profile API | Existing parser reused | Public profile bound to the queried SHA-256 email hash; neither deliverability nor current registration is established. |
| GitHub password reset | No | No recovery requests or private registration enumeration added. |
| Reddit password reset | No | No recovery requests or private registration enumeration added. |
| Discord forgot-password / timing inference | No | No recovery requests, timing analysis, or rate-limit-header inference added. |
| WordPress authentication-method lookup | No | No private authentication-method enumeration added. |

No reset adapters were live-tested or committed in this cycle. No claim is made
that these endpoints distinguish registered and unregistered addresses.
`unincognito/email_probe.py` is not added as a placeholder.

`email-check` runs HIBP and the public Gravatar channel concurrently. Its table
labels current registration as `unknown`. Two independent sources can increase
confidence in an evidence association; they do not establish current registration.
HIBP 404 and a missing public profile never become a `not_registered` claim.

HIBP retry handling follows the provider's `Retry-After`, with bounded retries and
an explicit incomplete result when the required wait exceeds the run's wait budget.
API keys remain in request headers and are excluded from receipts and output.
Direct HIBP lookup discloses the verified email to HIBP; the existing hash-range
channel remains available to callers of `EmailSources` using its default mode.

References: [HIBP API](https://haveibeenpwned.com/API/V3),
[Gravatar public profile API](https://docs.gravatar.com/api/profiles/).
