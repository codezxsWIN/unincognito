# Stripe billing

Local development defaults to `BILLING_DISABLED=true`. Signup, Free quotas,
provider settings and scans work without Stripe. Billing actions return 503
when disabled; no Stripe requests occur. This setting does not simulate a paid
subscription or change the stored plan.

To enable billing, configure `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, and
`STRIPE_PRO_PRICE_ID`, then set `BILLING_DISABLED=false`. Create one recurring
Pro Price in your own Stripe account. Free is the application's zero-cost
baseline; it does not create an unnecessary Stripe subscription. Start with
Stripe test credentials. The app does not create products, set prices or
charge a card during setup.

The integration uses Stripe's Python SDK 17.1.0 with API version
`2026-11-18.endive`. Configure a snapshot webhook endpoint at
`https://YOUR-HOST/webhooks/stripe` using that exact version. Subscribe to
`checkout.session.completed`, `customer.subscription.created`,
`customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid`
and `invoice.payment_failed`. Use the signing secret for that endpoint and mode,
not an API key or a different CLI listener secret.

Tenant administrators open `/settings/billing`, or use bearer-authenticated
`GET /api/billing`, `POST /api/billing/checkout`, and `POST /api/billing/portal`.
Checkout uses the configured Price and fixed return URLs; the caller cannot
supply a customer, tenant, Price or redirect destination. An open Checkout
session is reused. Existing subscriptions use the hosted customer portal.
The return page never grants Pro: a verified webhook must update entitlement.

Webhook verification uses the unmodified body and official SDK's five-minute
signature tolerance. Test/live mode and API version must match. The server
maps a customer through an internal opaque directory, never through untrusted
tenant metadata. It re-fetches the subscription under the tenant lock, so old
event payloads cannot restore obsolete entitlement. Processed event IDs are
stored transactionally; duplicate deliveries do not duplicate audit events.
Provider failures return 503 without acknowledging processing, allowing Stripe
to retry. Keep the server clock synchronized.

One unit of the configured Pro Price with `active` or `trialing` status receives
Pro quotas. Canceled, unpaid, paused, incomplete and unknown-price subscriptions
receive Free quotas. Scheduling cancellation preserves access while the
subscription remains active. A previously entitled `past_due` subscription
keeps Pro for `STRIPE_PAYMENT_GRACE_DAYS` (default seven, allowed 0–30).
Quota reads enforce expiry even without a later webhook; successful recovery
clears it. Existing monthly counters survive plan changes. Scan/request limits
come from the quota configuration, not an invented Stripe usage charge.

Raw events, card information and invoice/customer personal details are not
stored. Billing tables retain opaque Stripe references, state, dates and event
receipts. Audit records contain references and approved plan/state fields.
Stripe API requests are billing operations, separate from discovery-request
quotas, so an exhausted scan quota does not prevent an upgrade. Live Checkout
and a real charge require the deployment operator's Stripe account and keys;
mocked SDK transport tests do not demonstrate a real payment.

Primary references: [Python SDK](https://github.com/stripe/stripe-python),
[API versioning](https://docs.stripe.com/api/versioning),
[Checkout creation](https://docs.stripe.com/api/checkout/sessions/create),
[webhook verification](https://docs.stripe.com/events/manage-webhook-endpoints),
[subscription events](https://docs.stripe.com/billing/subscriptions/webhooks).
