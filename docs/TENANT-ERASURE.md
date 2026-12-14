# Workspace erasure

An authenticated tenant administrator can open **Account** in the workspace or
`/settings/account`. Type the tenant ID to confirm. The default grace period is
30 days, configurable with `ERASURE_GRACE_DAYS` (0–365). Selecting **Erase
permanently now** bypasses it. Ordinary operators cannot delete a shared tenant;
platform administrators can delete another tenant or expedite a scheduled request.

Submitting cancels the mapped Stripe subscription, interrupts queued/running
scans, revokes sessions and verification/reset links, and commits a disabled
tombstone. If subscription cancellation fails, nothing is disabled or erased.
The grace period delays data removal; it does not preserve access or provide an
automatic undo. Download the non-identifying deletion receipt shown by the UI.

The application checks due requests at startup and every 60 seconds while workers
are enabled. File or database failures leave the workspace disabled for retry;
one failed cleanup does not prevent other tenants from being erased. An immediate
request with a cleanup failure returns HTTP 503 with `state: pending_retry` and a
receipt, and clears the caller's session cookies. The maintenance log contains
only the exception class, never paths, emails, SQL parameters or tenant IDs.

Hard deletion removes the tenant's managed receipt directory and every owned
database row through foreign-key cascades: operators, consent, investigations,
evidence, graph, coverage, jobs, usage, provider keys, billing references and audit
events. Imported tenant 1 also loses the managed original single-tenant database
and receipt directories. External links/junctions are refused. In-flight receipt
and cooldown writes hold the same tenant lock as deletion and recheck the worker
lease and consent; a late response cannot recreate erased files. A replacement
tenant cannot inherit the deleted tenant's Stripe customer idempotency identity.

Only `deletion_log {id, action, created_at, mode}` survives. It has no tenant or
operator reference, email, IP, target hash or metadata. Other tenants' audit
entries targeting the erased tenant keep their own action/time but lose that
target and request context. Shared anonymous authentication throttle counters
expire during subsequent authentication requests; the erased email's keyed
counter is explicitly removed.

Operator backups, source ZIPs, downloaded exports and vendor-held payment records
are outside the managed store. The deployment operator must erase affected backup
sets or enforce a documented retention policy and prevent erased data from being
restored into service. The non-identifying deletion log cannot reconstruct a
tenant mapping from an old backup. Stripe cancellation does not delete Stripe's
financial records. Provider accounts and public source pages are unchanged.
