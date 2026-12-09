# Quorum Documentation

> **Start here** for human and agent onboarding. Spec authority remains [`MASTER_PROMPT.md`](../MASTER_PROMPT.md); this index maps everything else.

## Documentation layers

| Layer | Audience | Purpose | Key paths |
|-------|----------|---------|-----------|
| **Product** | Founders, design partners, YC | Why Quorum, wedge, metrics, GTM | [`MASTER_PROMPT.md`](../MASTER_PROMPT.md), [`YC_GO_TO_MARKET.md`](YC_GO_TO_MARKET.md) |
| **Architecture** | Engineers, agents | Modules, data model, agent graph, trust layer | [`ARCHITECTURE.md`](ARCHITECTURE.md), [`STACK.md`](STACK.md) |
| **Development** | Contributors | Build phases, salvage, skills, tests | [`../AGENTS.md`](../AGENTS.md), [`SALVAGE_PHASE2_PROMPT.md`](SALVAGE_PHASE2_PROMPT.md), [`.cursor/skills/`](../.cursor/skills/README.md) |
| **Operations** | Deploy, on-call | Fly/Vercel/Neon, cron, env vars | [`DEPLOY.md`](DEPLOY.md) |
| **Security & compliance** | Legal, enterprise buyers | Disclaimers, audit, data lifecycle | [`COMPLIANCE.md`](COMPLIANCE.md), [`AUTH.md`](AUTH.md) |
| **Integrations** | Design partners, engineers | MCP server, API keys and scopes | [`MCP.md`](MCP.md) |
| **Reference** | Salvage work | External repos on disk | [`REFERENCE_PROJECTS.md`](REFERENCE_PROJECTS.md) |

## Current build status (summary)

| Area | Status |
|------|--------|
| Core platform (Phases 0–6) | Shipped — API, RLS, ingestion, LangGraph, flywheel, War Room, billing scaffold |
| Salvage A–E | Done — social, news breadth, SEC depth, adapter, credibility + contradictions |
| Salvage F–H | Done — rating utils, benchmark-aware outcomes, risk math + eval backtest |
| Production | Fly API + worker, Vercel frontend — see [`DEPLOY.md`](DEPLOY.md) |

Update this table when a phase or salvage tranche completes.

## Doc by task

| I want to… | Read |
|------------|------|
| Understand the product wedge | [`MASTER_PROMPT.md`](../MASTER_PROMPT.md) Part 1 |
| Paste a greenfield build prompt | [`MASTER_PROMPT.md`](../MASTER_PROMPT.md) Part 3 |
| See module layout + graph topology | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| Port logic from old repos | [`SALVAGE_PHASE2_PROMPT.md`](SALVAGE_PHASE2_PROMPT.md), [`REFERENCE_PROJECTS.md`](REFERENCE_PROJECTS.md) |
| Run/deploy production | [`DEPLOY.md`](DEPLOY.md) |
| Configure Clerk / auth | [`AUTH.md`](AUTH.md) |
| Use Quorum from Claude via MCP / API keys | [`MCP.md`](MCP.md) |
| Add a migration or RLS policy | [`.cursor/skills/quorum-database/SKILL.md`](../.cursor/skills/quorum-database/SKILL.md) |
| Write or update docs | [`.cursor/skills/quorum-docs/SKILL.md`](../.cursor/skills/quorum-docs/SKILL.md) |

## Conventions

1. **Single source of truth** — Product/architecture rules live in `MASTER_PROMPT.md` + `.cursor/rules/`. Do not duplicate long spec prose; link instead.
2. **Ops runbooks** — Step-by-step deploy/cron/env in `docs/DEPLOY.md` and siblings; keep commands copy-pasteable.
3. **Agent prompts** — Paste-ready build/salvage blocks in `MASTER_PROMPT.md` / `SALVAGE_*_PROMPT.md`; not in README.
4. **Phase tracking** — Update `docs/README.md` status table + salvage tracker in `SALVAGE_PHASE2_PROMPT.md` when scope ships.
5. **No secrets** — `.env.example` only; never commit real keys in docs.

## Directory map

```
docs/
├── README.md              ← this index
├── ARCHITECTURE.md        ← system design at a glance
├── STACK.md               ← locked technology choices
├── DEPLOY.md              ← production runbook
├── AUTH.md                  ← Clerk + API auth
├── COMPLIANCE.md          ← disclaimers, audit, GDPR surface
├── REFERENCE_PROJECTS.md  ← local salvage sources
├── SALVAGE_PHASE2_PROMPT.md
└── YC_GO_TO_MARKET.md
```
