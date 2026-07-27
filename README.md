# Quorum

AI research team for boutique investment firms — defensible, auditable investment theses.

## Status

**Salvage A–H shipped** — multi-source ingestion, market adapter, credibility + contradictions, plus rating utils, benchmark-aware outcomes, and risk math + eval backtest. Core platform Phases 0–6 live in production ([`quorum.intelliforge.tech`](https://quorum.intelliforge.tech)). Production runbook: [`docs/DEPLOY.md`](docs/DEPLOY.md).

```bash
docker compose up -d postgres redis
$env:DATABASE_URL="postgresql+asyncpg://quorum:quorum@localhost:5432/quorum"
$env:APP_ENV="development"
$env:QUORUM_INGESTION_STUB="1"
$env:QUORUM_LLM_STUB="1"
alembic upgrade head
pytest tests/ -v
```

## Quick links

| Doc | Purpose |
|-----|---------|
| [docs/README.md](docs/README.md) | **Documentation hub** — layers, status, task index |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modules, agent graph, trust layer |
| [MASTER_PROMPT.md](MASTER_PROMPT.md) | Product spec + build prompt |
| [AGENTS.md](AGENTS.md) | Agent onboarding guide |
| [docs/STACK.md](docs/STACK.md) | Technology choices |
| [docs/YC_GO_TO_MARKET.md](docs/YC_GO_TO_MARKET.md) | Design partners, demo runbook, PostHog metrics |
| [docs/REFERENCE_PROJECTS.md](docs/REFERENCE_PROJECTS.md) | Local repos to salvage from |
| [.cursor/skills/README.md](.cursor/skills/README.md) | Project agent skills |

## Start building

```
@.cursor/skills/quorum-build/SKILL.md
Begin Phase 0 — show proposed file tree and docker-compose before bulk code.
```

## Reference projects (local)

- `../financial-data-ingestion` — primary domain logic
- `../TradingAgents` — upstream agent framework
- `../social-media-agency` — FastAPI SaaS patterns
