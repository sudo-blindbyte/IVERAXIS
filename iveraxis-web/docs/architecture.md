# Iveraxis architecture (Phase 1 draft, for review)

Decisions marked **Decide** need your answer before backend code starts.

## 1. System architecture

Modular monolith (FastAPI) plus separately deployed scan workers. No microservices in the MVP.

```
Browser -> Next.js (frontend) -> Nginx / gateway -> FastAPI API
                                                    |-- PostgreSQL (source of truth)
                                                    |-- Redis (queue, rate limits, event stream)
                                                    '-- S3-compatible storage (reports, artifacts)
Redis queue -> Scan workers (isolated network) -> tool adapters -> normalizer -> findings in PostgreSQL
Redis Streams -> API -> SSE -> live scan page
```

The scan workers have no access to the main database credentials with write rights beyond their own job tables, and their network egress is restricted (see 7).

## 2. Database (Phase 1 tables)

```mermaid
erDiagram
  users ||--o{ organization_members : has
  organizations ||--o{ organization_members : has
  organizations ||--o{ assets : owns
  assets ||--o{ asset_verifications : proves
  assets ||--o{ asset_authorizations : allows
  assets ||--o{ scans : targets
  scans ||--o{ scan_stages : has
  scans ||--o{ scan_events : emits
  scans ||--o{ findings : produces
  findings ||--o{ finding_history : tracks
  organizations ||--o{ audit_logs : records
  organizations ||--o{ reports : receives
```

Every customer-owned table carries `organization_id`. PostgreSQL Row-Level Security is the second layer after API checks. Phase 2 adds billing and credit tables.

## 3. Repository structure

```
iveraxis/
  frontend/   (this Next.js project, moved here)
  backend/app/{auth,organizations,assets,verification,authorization,scans,findings,reports,notifications,admin,core}
  backend/{migrations,tests}
  scanner/{orchestrator,adapters,profiles,parsers,validators,workers}
  infrastructure/{docker,nginx}
  docs/
  docker-compose.yml  .env.example
```

## 4. API (versioned, `/api/v1`)

`auth`, `users`, `organizations`, `assets`, `verification`, `authorizations`, `scans`, `findings`, `reports`, `notifications`, `admin`.
Scan lifecycle: `POST /scans`, `GET /scans/{id}`, `GET /scans/{id}/events` (SSE), `GET /scans/{id}/findings`, `POST /scans/{id}/cancel`, `GET /scans/{id}/report`.
Every endpoint checks login, organization, role, asset authorization and a rate limit. `POST /scans` requires an idempotency key.

## 5. Login and permissions

- Email and password with Argon2id, email verification, TOTP two-factor.
- HttpOnly, Secure, SameSite cookies. Short access token, rotating refresh token, logout everywhere, login history.
- CSRF token on state-changing requests. Lockout and throttling after repeated failures.
- Roles: Super Admin, Owner, Security Admin, Analyst, Viewer. Permission checks live in one backend module and are tested per role.

## 6. Domain verification and scan authorization

1. **Business**: business email plus organization details. Manual review for risky accounts.
2. **Domain**: DNS TXT at `_iveraxis.<domain>` or file at `/.well-known/iveraxis-verify.txt`. Stored with method, timestamp, expiry and evidence.
3. **Scan authorization**: hosts, paths, categories, intensity, time window, exclusions, expiry. Advanced scans need an extra approval. Revocation takes effect before the next request.

The API checks all three before queueing. The worker checks again before it starts and before every request.

## 7. Scanner execution

- Workers take jobs from Redis, run each tool through an adapter (fixed executable path, validated arguments, timeout, CPU and memory limit, non-root container).
- No user text is ever placed in a shell command.
- Before running, and on every redirect, the target is resolved and rejected if it is private, loopback, link-local, reserved or a cloud metadata address (IPv4 and IPv6). Resolution is re-checked to defeat DNS rebinding.
- The worker network allows only outbound traffic to the target. Per-organization concurrency limits and per-target rate limits apply.
- Adapters output a common finding shape with severity and confidence kept separate. Duplicates across scans merge by a stable fingerprint.

## 8. Live events

Workers publish `scan.started`, `scan.stage.started`, `scan.stage.completed`, `scan.finding.discovered`, `scan.warning`, `scan.progress.updated`, `scan.completed`, `scan.failed`, `scan.cancelled` to a Redis Stream. The API stores important events in `scan_events` and serves them over SSE. A client that reconnects sends its last event id and gets everything it missed. Findings appear only after the scanner produced and validated them.

## 9. Pricing and credits (Phase 2, designed now)

A `credit_transactions` ledger (append-only) and a `credit_accounts` balance. A scan reserves credits when queued and settles them on completion, and refunds them on cancellation or failure before work started. Plan limits (websites, scans, seats) come from `subscription_plans`. Payments are confirmed only by Razorpay or Stripe webhooks, never by the browser. Credit costs from your spec (1, 5, 15) are placeholders until measured.

## 10. Phase 1 plan

| Part | Output | Main risk |
|---|---|---|
| 3 | Remaining public pages (done) | Legal text needs a lawyer |
| 4 | Backend foundation and login | Email delivery setup |
| 5 | Websites, verification, authorization | DNS check edge cases |
| 6 | Scan engine, custom checks, ZAP passive, SSRF protection | Isolation and safe defaults |
| 7 | Customer dashboard | Keeping UI tied to real data only |
| 8 | Findings, AI explanations, PDF reports | AI must not invent evidence |
| 9 | Admin, audit log, notifications | Scope creep |

## Decide

1. **Hosting**: one cloud VM with Docker Compose to start, or a managed container service?
2. **Email service**: for verification and alerts (for example AWS SES, Resend, Brevo).
3. **AI provider and budget** for finding explanations.
4. **ZAP in Phase 1**: it needs a Java runtime and more memory per worker. Keep it, or start with custom checks only and add ZAP right after?
