# Quorum Compliance

Quorum is **research tooling for boutique investment firms**, not a robo-advisor or trade execution platform. This document describes compliance defaults for Phase 8.

## Not investment advice

All thesis outputs, War Room streams, Decision Journal entries, and shared reports include:

> This is research tooling, not investment advice. Past performance does not guarantee future results.

The API adds an `X-Quorum-Disclaimer` header on every response with the same text. Reports are watermarked with "Not investment advice".

Human review before investment committee or client-facing use is expected and supported by the product design (evidence graph, debate transcripts, audit trail).

## Data retention

| Data | Retention |
|------|-----------|
| Analysis runs, claims, evidence | Org lifetime; exportable |
| Decision journal + outcomes | Org lifetime; feeds flywheel |
| Reports (R2) | Signed URLs expire; object TTL per org policy |
| Audit logs | Append-only; retained for compliance review |
| Usage records | Billing metering; retained while subscription active |

Deletion requests are logged and processed manually in Phase 8 scaffold (30-day SLA target documented; automated cascade in a later phase).

## Data export (GDPR-style portability)

**Endpoint:** `GET /api/v1/compliance/export` (admin only)

Returns a JSON bundle of org-scoped data: organization profile, memberships, analysis run metadata, decisions, watchlists, and report references. Sensitive fields (API key hashes, raw evidence content) may be summarized in scaffold mode.

Each export appends an immutable `data_export` row to `audit_logs`.

## Per-run research record

**Endpoint:** `GET /api/v1/compliance/runs/{run_id}/research-record` (analyst, manager, admin)

A hashed JSON record of one completed run: claims with evidence spans and source URLs, debate
transcripts, PM decision with dissent, HITL reviewer, model routes, and cost. Each export
appends a `research_record_exported` audit row with the record's `content_sha256`. Details and
limits: [COMPLIANCE_POSITIONING.md](COMPLIANCE_POSITIONING.md) §4.

**PDF:** `GET /api/v1/compliance/runs/{run_id}/research-record.pdf` (same roles) renders the same
record for printing or filing. Every page footer carries "Not investment advice" and the record's
`content_sha256`, which is also returned in the `X-Content-SHA256` header and matches the JSON
export of the same run. PDF exports are audited the same way, with `format: "pdf"`.

## Data deletion request

**Endpoint:** `POST /api/v1/compliance/data-deletion-request` (admin only)

Accepts an optional reason, writes a `data_deletion_requested` audit log entry, and returns `202 Accepted` with a request id. Actual deletion requires manual review and cascade policy execution (documented, not automated in Phase 8 scaffold).

## Audit trail

Append-only `audit_logs` capture: data exports, research-record exports, HITL review submissions, deletion requests, API key creation, report sharing, and decision finalization. Rows are never updated or deleted.

## Tenant isolation

All tenant tables use Postgres RLS on `org_id`. Cross-org access is denied at the database layer.

## Incident response

For security or data incidents, contact your Quorum deployment operator. Production deployments should document an on-call contact in runbooks (Phase 8 deploy docs).

## Out of scope

- Trade execution for retail users
- Personalized investment recommendations without human review option
- Silent stub/degraded mode without labeling
