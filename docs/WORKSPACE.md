# Operator workspace

Open `/app` on your HTTPS deployment after signing up, verifying your address
and signing in. Authentication configuration and local HTTPS setup are in
[AUTHENTICATION.md](AUTHENTICATION.md). Development verification links can be
printed locally with `saas-serve --dev-auth-links`; production uses SMTP.

Choose **Provider keys** and save this workspace's Tavily key. HIBP is optional.
The page shows only each key's last four characters. A configured key is checked
by its provider when requests run; it is not a promise that a subscription has
remaining credit. See [PROVIDER-KEYS.md](PROVIDER-KEYS.md).

Choose **New investigation**, select email, public profile or name, and supply
the seed. Add the subject's city, college, employer or role. A name search
requires a role before submission. Confirm adult-subject consent, choose a
request budget and select anonymization if needed. Admission reserves a scan;
jobs above the plan's concurrency limit wait in the queue. The dashboard shows
monthly usage, running jobs and queued jobs. See [QUOTAS.md](QUOTAS.md).

Select a saved investigation to open its graph. The seed stays at the center;
connections come from saved evidence. Drag or use arrow keys to pan, use the
zoom buttons or scroll wheel to zoom, and choose **Fit** to restore the full
view. Select a node or a numbered connection to inspect all its source records.
Quotes, retrieval times, source URLs, hashes and available confidence arithmetic
remain accessible. Excluded leads require explicit inclusion. A disconnected
lead is not drawn with an invented connection.

The Findings filter applies to evidence, email observations, discovered handles,
coverage and network activity. Each table exports filtered CSV. **Export JSON**
downloads the saved graph and provenance. Exports recheck current consent and
write an audit event. Anonymized quotes are marked redacted; hashes still refer
to the original private receipt bytes. Formula-shaped CSV values are escaped
for spreadsheet use. History uses explicit older/latest pages, including runs
beyond the first 100. The API returns
`{"investigations": [...], "next_cursor": ...}`; pass `before` to continue.

Tenant administrators can view **Plan & usage**, **Provider keys**, and **Audit
log**. Billing is disabled unless the server operator configures Stripe; see
[BILLING.md](BILLING.md). Audit pagination and stored fields are described in
[AUDIT.md](AUDIT.md). Ordinary operators cannot change administrative settings.

To attach an operator to an existing migrated tenant, a trusted server
administrator runs:

```powershell
python -m unincognito --data data/saas operator-add --tenant 1 --email owner@example.org --role tenant_admin --verified --confirm-local-admin
```

Omit password flags for a hidden prompt. `--password-env NAME` or
`--password-file PATH` also accepts a private password without placing it in
command arguments. `--verified` records the server administrator's attestation;
it does not infer email ownership from public data. This command preserves
existing subjects and investigations. Explicit `--role platform_admin` grants
the separate platform role; public signup always creates a new tenant admin.

Platform administrators can page through tenants, usage and platform audit
events. Suspension interrupts queued/running work and revokes sessions; resume
requires a new sign-in. Type the exact tenant ID to request immediate permanent
deletion. Deletion cancels a mapped subscription before disabling the workspace,
removes managed tenant files and cascades tenant-owned rows. File-cleanup failure
leaves the workspace disabled and reports pending erasure for retry. The
surviving deletion receipt contains no tenant or operator identifiers.

Focused UI checks:

```powershell
npm ci
npm run test:saas-graph
npm run test:saas-ui
```

Browser checks use installed Chrome by default (`PLAYWRIGHT_CHANNEL` can select
another installed supported browser), a temporary HTTPS server and synthetic
discovery responses. They verify signup through export, mobile layout and
platform administration, write labelled screenshots/receipts, then remove the
temporary data. They do not demonstrate a live provider lookup or real payment.
