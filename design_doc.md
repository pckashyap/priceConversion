# Design Document: The Simple Order Book

**Version:** 0.1 (v0 architecture)
**Audience:** Engineering, Security, Compliance
**Status:** Draft for review

## 1. System Overview

A mobile-first order management + UPI payment + WhatsApp messaging platform for Indian micro-merchants. Owner-operated, offline-tolerant, single-tenant-per-merchant data model on shared infrastructure.

### 1.1 High-Level Architecture

Clients:
- Flutter Mobile App (Owner's phone) with Drift/SQLite local DB and sync engine
- Next.js Admin/Web on Vercel (marketing + internal admin only)

Edge:
- API Gateway (Cloudflare WAF + rate limiting)
- TLS 1.3, JWT (short-lived) + rotating refresh tokens

Services (Railway/Render, Mumbai region):
- NestJS API service
- Webhook service (Razorpay, WhatsApp)
- Worker service (BullMQ: reminders, reconciliation, messages)

Data:
- Postgres (Supabase managed, ap-south-1) with encryption at rest and PITR backups
- Redis (queues, rate limits)
- Object storage (Cloudflare R2 / S3 Mumbai) for receipts and item photos

External Integrations:
- Razorpay (PA/PG, PCI-DSS compliant)
- MSG91 (OTP)
- WhatsApp Cloud API (deferred to v1)

Data residency: All primary stores in ap-south-1 (Mumbai) to satisfy RBI data localization.

## 2. Component Responsibilities

| Component | Responsibility | Tech |
|---|---|---|
| Mobile client | UI, local DB, offline queue, sync, UPI Intent launch | Flutter + Drift |
| API service | Auth, CRUD, order state machine, idempotent writes | NestJS |
| Webhook service | Razorpay/WhatsApp callbacks, signature verification | NestJS (separate process) |
| Worker | Reminders, recon sweep, WhatsApp sends, retries | NestJS + BullMQ |
| Postgres | OLTP, multi-tenant via tenant_id, RLS as defense-in-depth | Supabase managed PG |
| Redis | Queue, rate-limit counters, short-lived caches | Upstash / managed |
| Object storage | Receipts, photos | Cloudflare R2 (Mumbai) |
| Secrets | API keys, webhook secrets | AWS Secrets Manager / Doppler |
| Observability | Logs, metrics, traces, audit trail | OpenTelemetry -> Grafana Cloud |

## 3. Data Model (Core Tables)

```
merchant(id uuid pk, business_type, legal_name, gstin?, upi_vpa,
         razorpay_account_id?, kyc_status, data_region, created_at)

merchant_user(id, merchant_id fk, phone_e164, role, last_login_at,
              status, mfa_enrolled_at)

customer(id, merchant_id fk, name, phone_e164_hash, phone_e164_enc,
         tags[], last_order_at)

item(id, merchant_id fk, name, price_minor, unit, category, active)

order(id uuid pk, merchant_id fk, customer_id fk, status, total_minor,
      currency='INR', upi_ref?, razorpay_order_id?, idempotency_key uq,
      created_at, updated_at, version int)

order_line(id, order_id fk, item_id fk, qty, unit_price_minor_snapshot,
           tax_minor_snapshot)

payment(id, order_id fk, provider, provider_ref uq, amount_minor,
        status, signature_verified bool, raw_payload_ref, paid_at)

reminder_job(id, merchant_id, customer_id, type, scheduled_at, sent_at?)

audit_log(id, actor_type, actor_id, merchant_id, action, entity, entity_id,
          before_jsonb, after_jsonb, ip, ua, ts)

webhook_event(id, provider, provider_event_id uq, signature, payload_enc,
              status, attempts, received_at)
```

Key principles:
- All money in minor units (paise) as bigint. Never floats.
- Append-only for payment, audit_log, webhook_event.
- idempotency_key required on every order/payment write.
- PII columns encrypted at column level (pgcrypto / app-side AES-GCM with KMS).
- Tenant scoping enforced in app layer + Postgres RLS as a second wall.

## 4. Sequence Diagrams

### 4.1 Owner Onboarding

```
Owner (Flutter) -> API: POST /auth/otp/request {phone}
API -> MSG91: send OTP (rate-limited)
MSG91 -> Owner: SMS OTP
Owner -> API: POST /auth/otp/verify {phone, code}
API -> DB: upsert merchant_user, create merchant
API -> Owner: {access_token (15m), refresh_token (30d)}
Owner -> API: POST /merchants/me {business_type, vpa}
API -> DB: persist; KYC status = pending
Owner -> API: POST /merchants/me/razorpay/onboard (optional)
API -> Razorpay: create linked account, return KYC URL
Razorpay -> Owner: KYC web flow

Note: Merchant operates in UPI-manual mode until Razorpay KYC clears.
```

### 4.2 Order Creation (Offline -> Online Sync)

```
Owner -> SQLite: create order (uuid v7, idempotency_key)
SQLite -> Owner: order saved offline

Note: Owner shares wa.me link immediately using local data.

SQLite -> API: POST /orders (when online) Idempotency-Key header
API -> DB: SELECT existing by idempotency_key
  if new:
    API -> DB: INSERT order + lines (txn)
    API -> DB: audit_log row
  else:
    API -> SQLite: return existing order (200)
API -> SQLite: server order id, version
SQLite -> SQLite: reconcile local row, mark synced
```

### 4.3 Payment via Razorpay Link

```
Owner -> API: POST /orders/{id}/payment-link
API -> Razorpay: create payment link (amount, ref=order_id)
Razorpay -> API: short URL
API -> Owner: URL; owner sends via wa.me
Owner -> WhatsApp: share link
Customer -> Razorpay: opens link, pays via UPI app
Razorpay -> Webhook Svc: POST /webhooks/razorpay (HMAC signed)
Webhook Svc: verify X-Razorpay-Signature (HMAC-SHA256)
Webhook Svc -> DB: INSERT webhook_event (unique provider_event_id)
  if duplicate:
    -> Razorpay: 200 OK (no-op)
  else:
    Webhook Svc -> DB: txn: payment row + order.status='paid'
    Webhook Svc -> Queue: enqueue thank-you message
    -> Razorpay: 200 OK
Queue -> API: send WhatsApp template (Cloud API)
API -> Customer: thank-you message
Owner -> API: GET /orders (poll or push)
API -> Owner: order shows Paid
```

### 4.4 Manual UPI Reconciliation (no Razorpay)

```
Flutter: build upi://pay?pa=vpa&am=...&tr=ORDER_REF
Owner: shares link via WhatsApp

Note: Customer pays; bank SMS arrives on owner phone.

Owner -> Flutter: taps "Mark as Paid" on order
Flutter -> API: POST /orders/{id}/payments {method=manual_upi, ref?}
API -> DB: payment row (signature_verified=false), order=paid
API -> DB: audit_log (manual confirmation, actor=owner)
API -> Flutter: ok
```

### 4.5 Reorder Reminder (Owner-Approved)

```
Worker (cron) -> DB: query inactive customers (>14d, cap 1/wk)
Worker -> DB: insert reminder_job rows (status=pending)
Owner App -> API: GET /reminders/pending
API -> Owner App: list
Owner -> Owner App: tap "Send" per customer
Owner App -> WhatsApp: open wa.me with templated text
Owner -> WhatsApp: confirm send
Owner App -> API: POST /reminders/{id}/sent
```

Note: Send is owner-initiated from owner's WhatsApp number. Avoids template-approval friction and policy violations.

## 5. Security Architecture

### 5.1 Identity & Access
- Auth: Phone OTP via MSG91 (6-digit, 5-min TTL, 5 attempts, exponential backoff).
- Tokens: JWT access (15 min) + refresh (rotating, 30d, stored hashed in DB).
- MFA: Optional TOTP for owners; mandatory for any merchant accessing reports > Rs 5L/month.
- Device binding: Refresh token bound to device public key; rotation on every use; reuse detection revokes the family.
- Admin access: Internal staff use SSO (Google Workspace) + hardware key; all admin actions logged with reason field.

### 5.2 Transport & Network
- TLS 1.3 only; HSTS preload.
- Certificate pinning in mobile app (with kill-switch for rotation).
- Cloudflare WAF in front of API; per-IP and per-merchant rate limits.
- Webhook endpoints on a separate hostname with allowlisted source IPs (Razorpay published ranges).

### 5.3 Data Protection

| Data | At rest | In transit | In logs |
|---|---|---|---|
| Customer phone | AES-256-GCM (KMS-wrapped DEK) + blind-index hash | TLS 1.3 | Masked (+91XXXXXX1234) |
| UPI VPA | Encrypted | TLS 1.3 | Masked |
| Razorpay secrets | Secrets Manager | TLS | Never logged |
| Webhook payloads | Encrypted blob, 90-day TTL | TLS | Hash only |
| Backups | Encrypted (provider-managed KMS) | - | - |

- No card data ever touches our systems. All card flows occur on Razorpay-hosted pages, keeping us out of PCI-DSS scope (SAQ-A at most).
- Field-level encryption for PII; keys rotated annually, envelope-encrypted with AWS KMS (Mumbai region).
- Tokenization for customer phone numbers used in joins (HMAC-SHA256 with per-tenant pepper).

### 5.4 Application Security
- Input validation via class-validator at controller boundary.
- Parameterized queries only (TypeORM/Prisma); no string SQL.
- Output encoding; CSP on web admin.
- CSRF tokens on web admin; SameSite=strict cookies.
- Idempotency keys mandatory on all state-changing POSTs.
- Webhook HMAC verification + replay window (<= 5 min) + provider_event_id uniqueness.
- Dependency scanning (Snyk/Dependabot), SAST (Semgrep), container scanning in CI.
- Secrets never in source; pre-commit gitleaks hook.

### 5.5 Tenancy Isolation
- Every table has merchant_id; every query routed through a TenantScopedRepository that injects the predicate.
- Postgres RLS policies as defense-in-depth: USING (merchant_id = current_setting('app.merchant_id')::uuid).
- Connection-level SET app.merchant_id per request.
- Cross-tenant queries (admin reports) require explicit BYPASS_RLS role + audit log entry.

### 5.6 Audit & Monitoring
- Append-only audit_log partitioned by month; 7-year retention.
- All auth events, payment events, admin actions, data exports logged with actor, IP, UA, request id.
- Anomaly alerts: spike in failed OTP, payment marked-paid without webhook, mass data export, unusual login geo.
- Centralized logs with PII scrubbing at the collector.

### 5.7 Mobile Hardening
- Local SQLite encrypted with SQLCipher; key in Android Keystore / iOS Keychain.
- Root/jailbreak detection (warn, don't block).
- No screenshots on payment screens (FLAG_SECURE).
- Biometric unlock for app open (optional, default on).

## 6. RBI / Indian Regulatory Compliance

### 6.1 Applicable Regulations

| Regulation | Applies because | How we comply |
|---|---|---|
| RBI Payment Aggregator / Payment Gateway guidelines (Mar 2020, updated) | We facilitate payments | We do not act as a PA. Settlement happens merchant-to-customer directly via Razorpay (a licensed PA). We are a technology service provider to the merchant. |
| RBI Storage of Payment System Data (Apr 2018) | We touch payment metadata | All payment-related data stored only in India (ap-south-1). No cross-border replication. Backups in India. |
| DPDP Act, 2023 | We process personal data | Consent captured at onboarding; purpose limitation; data principal rights flow (access, correction, erasure); breach notification within 72 hrs to DPB; DPO appointed. |
| IT Act 2000 + SPDI Rules 2011 | Sensitive personal data | Reasonable security practices (ISO 27001-aligned); privacy policy published; grievance officer named. |
| PCI-DSS | Card data | Not in scope - Razorpay-hosted checkout. We complete annual SAQ-A. |
| GST (CGST Act) | Invoicing | Optional GST invoice generation with sequential invoice numbers, GSTIN, HSN, tax breakup; e-invoice integration deferred to v1. |
| TRAI commercial communication | WhatsApp/SMS reminders | Owner-initiated only at v0; for automated sends in v1, use DLT-registered templates and consent records. |

### 6.2 Data Localization Implementation
- Primary DB region: AWS ap-south-1 (Mumbai) via Supabase India region or self-hosted RDS.
- Object storage: Cloudflare R2 with jurisdiction = India, or AWS S3 Mumbai.
- Backups: Same region, encrypted, 35-day PITR + 1-year cold archive.
- Logs/observability: Grafana Cloud India region, or self-hosted Loki in Mumbai.
- No third-party processor receives payment data outside India. Razorpay and MSG91 are India-domiciled.
- Vercel: acceptable for marketing site only - it must not see payment or customer PII. Admin panel calls API in Mumbai.

### 6.3 Customer Consent & DPDP Operational Flow
- Onboarding screens capture explicit consent for: storing customer contacts, sending WhatsApp/SMS, sharing data with Razorpay.
- Consent records stored with timestamp, version, IP.
- Data principal rights API:
    - GET /me/data-export (machine-readable JSON, 30-day SLA)
    - POST /me/erasure (soft-delete + scheduled hard-delete after legal-hold period)
- Privacy policy + grievance officer linked from app footer.

### 6.4 Incident Response
- Runbook: detect -> contain -> assess -> notify (DPB within 72 hrs, affected users without undue delay) -> remediate -> post-mortem.
- Quarterly tabletop exercises.
- Bug bounty (private, via BugCrowd) once we cross 1k merchants.

## 7. Reliability & Operations

- SLO: API p95 < 400 ms, availability 99.5% (v0).
- Backups: PITR 35 days; weekly logical dump tested monthly via restore drill.
- Deployments: Blue/green; feature flags via Unleash or LaunchDarkly free tier.
- Migrations: Backwards-compatible only; expand-then-contract.
- Disaster recovery: RPO 15 min, RTO 4 h; cross-AZ within ap-south-1.

## 8. Open Questions for Stakeholders

1. Do we want to pursue our own PA license eventually, or stay dependent on Razorpay long-term?
2. Geographic rollout - single state first (for ground support) or all-India?
3. Pricing model: free tier + Razorpay revenue share, or flat Rs/month? Affects auth and reporting design.
4. Do we need Tally / Zoho Books export at v1?

## 9. v0 Build Plan (8-10 weeks)

| Week | Deliverable |
|---|---|
| 1-2 | Auth (OTP), merchant onboarding, Postgres + RLS setup, CI/CD |
| 3-4 | Items, customers, offline-first sync engine in Flutter |
| 5-6 | Order creation, wa.me share, manual UPI mark-paid |
| 7 | Razorpay payment links + webhook + reconciliation |
| 8 | Today screen, history, daily revenue report |
| 9 | Security hardening pass, pen test (external), DPDP flows |
| 10 | Closed beta with 10 merchants in 1 city |
