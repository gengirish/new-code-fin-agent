# Quorum Agent Skills

Project-scoped skills for building **Quorum** — the AI research team for boutique investment firms.

## Skills

| Skill | Use when |
|-------|----------|
| [quorum-build](quorum-build/SKILL.md) | Starting a phase, repo skeleton, CI |
| [quorum-agents](quorum-agents/SKILL.md) | LangGraph graph, nodes, prompts, streaming |
| [quorum-ingestion](quorum-ingestion/SKILL.md) | Yahoo/SEC/news/social data + evidence rows |
| [quorum-database](quorum-database/SKILL.md) | Migrations, RLS, pgvector, repositories |
| [quorum-frontend](quorum-frontend/SKILL.md) | War Room, Trust panel, Decision Journal |
| [quorum-flywheel](quorum-flywheel/SKILL.md) | Outcomes, lessons, calibration metrics |
| [quorum-deploy](quorum-deploy/SKILL.md) | Docker, CI/CD, Vercel/Fly/Neon/Upstash |
| [quorum-salvage](quorum-salvage/SKILL.md) | Porting from reference projects |
| [quorum-reports](quorum-reports/SKILL.md) | Cited HTML/PDF reports, R2 storage |
| [quorum-evals](quorum-evals/SKILL.md) | CI eval harness, golden datasets |
| [quorum-docs](quorum-docs/SKILL.md) | Documentation index, architecture notes, runbooks, status sync |

## Rules

See `.cursor/rules/` — `quorum-core.mdc` always applies.

## Reference docs

- `docs/README.md` — documentation hub (layers, status, task index)
- `docs/ARCHITECTURE.md` — modules, agent graph, trust layer
- `MASTER_PROMPT.md` — product + architecture spec
- `docs/REFERENCE_PROJECTS.md` — studied repos on disk
- `docs/STACK.md` — technology choices
- `docs/reference/TRADINGAGENTS_INTEGRATION.md` — multi-agent integration spec

## Personal skills (global, use alongside)

From `~/.cursor/skills/` and Vercel plugin:

- `deploy-vercel` — frontend deploy
- `auth-js-integration` / Vercel `auth` — Clerk patterns
- Vercel `nextjs`, `shadcn`, `ai-sdk`, `workflow` — frontend + LLM gateway

## Invoke in Cursor

```
@.cursor/skills/quorum-build/SKILL.md
Begin Phase 0 per MASTER_PROMPT
```
