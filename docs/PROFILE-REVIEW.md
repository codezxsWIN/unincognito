# Confirm the subject before spending requests on namesakes

This workflow supersedes the earlier automatic live name-scan behavior. A matching name is a search proposal, not permission to investigate another person with that name. A student and a physician may share a name; the operator must choose the correct profile.

Live name intake now requires occupation plus city, college or employer, or an owned seed URL. Missing information is refused before transport creation/provider requests. The shortlist prioritizes the supplied college/employer/city and role in its web queries. Public platform name lookups can still return namesakes; they do not trigger profile expansion.

The first phase retains indexed quotations and URLs, then stops in awaiting-review. Every candidate is unchecked. The review shows the subject brief and actual source quotations, including a role-mismatch prompt when a student brief meets a result mentioning a doctor or medical role. The operator explicitly selects profiles or skips them. Selected profiles may be read; rejected profiles are retained as scope exclusions without an account-absence claim and are omitted from the main graph.

Subsequent ambiguous search proposals, email-search hits and guessed-handle profiles pause before target retrieval. Actual published self-links from approved sources remain traversable. Approval is traversal permission and adds no scoring evidence. Continuations retain receipts, timestamps, prior request counts, search limits, hop distance and active-time budgets; manual review time is not charged as scanning time. New runs link to the previous review, whose history is labelled reviewed rather than still waiting. Consent and subject/mode binding are checked again before continuation; arbitrary URLs outside the pending shortlist cannot be approved through the API.

The browser restores waiting reviews after reload. The API is confirmation-gated by default for live work. The CLI and default live Engine API also pause; CLI automatic expansion requires explicit --unattended. Evaluation is an intentionally automatic batch workflow, with all cohort briefs checked before its first request. Offline fixtures remain available without human confirmation because they make no external requests.

## Verification

Regression coverage includes missing-brief refusal before transport, targeted search ordering, no profile/reader calls during shortlisting, selected-student-only retrieval, zero doctor retrieval, no calls when skipping, no automatic guessed-profile fetches, out-of-shortlist rejection, changed-consent refusal, unchanged confidence on approval, cumulative request/time limits, real local HTTP review/continuation/history and CLI/batch preflight refusal.

An isolated browser test used an explicitly named SYNTHETIC QA student/doctor fixture with external networking disabled. It verified unchecked defaults, the occupation prompt, reload restoration, student-only approval and another pause before guessed accounts. Its profile-call log contains only the approved synthetic GitHub URL. It does not represent a new live scan of Akshay or another real person. Previous real-run reports retain their original engine hashes and are historical evidence, not new results from this workflow.

The main account graph remains visible by default, with the subject at the center. Profile review controls appear above it when a decision is required.
