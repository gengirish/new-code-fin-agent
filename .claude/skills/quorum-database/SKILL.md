---
name: quorum-database
description: Postgres schema, Alembic migrations, Row-Level Security, pgvector embeddings, and repository patterns for Quorum multi-tenant SaaS. Use when creating tables, migrations, ORM models, or tenant-scoped queries.
---

# Quorum Data Layer

## Extensions

```sql
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS vector;
```

## Core tenant tables

- `organizations`, `users`, `memberships` (roles: admin, manager, analyst, viewer)
- `api_keys` (scoped, hashed)
- `audit_logs` (append-only)

## Research tables

- `analysis_runs`, `agent_steps`, `debate_transcripts`
- `evidence`, `claims`, `claim_evidence`
- `decisions`, `outcomes`, `lessons`
- `watchlists`, `watchlist_items`, `reports`

## RLS

Enable on ALL tables with `org_id`. Set session var in middleware:

```python
async with session.begin():
    await session.execute(text(f"SET LOCAL app.current_org_id = '{org_id}'"))
```

Test: raw query with wrong org_id must return zero rows.

## Alembic workflow

```bash
alembic revision --autogenerate -m "add evidence table"
alembic upgrade head
```

Configure `env.py` with async engine + `target_metadata = Base.metadata`.

## Repository example

```python
class EvidenceRepository:
    async def create_batch(self, session: AsyncSession, rows: list[Evidence]) -> None:
        session.add_all(rows)

    async def search_similar(
        self, session: AsyncSession, org_id: UUID, embedding: list[float], k: int = 5
    ) -> list[Evidence]:
        # pgvector cosine distance, always filter org_id
        ...
```

## Reference

Multi-tenant patterns: `social-media-agency/.cursor/skills/agency-database/SKILL.md`

Port market data models from `financial-data-ingestion/database/models.py` — add `org_id` + RLS.
