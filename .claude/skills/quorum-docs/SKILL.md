---
name: quorum-docs
description: >-
  Write and maintain Quorum documentation — docs hub, architecture notes,
  runbooks, salvage trackers, and AGENTS/README sync. Use when adding features,
  completing build phases, updating deploy steps, or when the user asks for docs,
  documentation layer, or onboarding material.
---

# Quorum Documentation

## Source of truth hierarchy

1. **`MASTER_PROMPT.md`** — product spec, non-negotiables, phased build prompt
2. **`.cursor/rules/`** — always-on agent constraints (`quorum-core.mdc`, etc.)
3. **`docs/`** — operational and architectural docs (this skill)
4. **`.cursor/skills/`** — task-specific agent workflows

Never fork long spec text into multiple files. **Link** to the authority; add only delta (status, commands, file maps).

## Documentation layers

| Layer | Path | Update when |
|-------|------|-------------|
| Index | `docs/README.md` | New top-level doc, phase completes, salvage tranche ships |
| Architecture | `docs/ARCHITECTURE.md` | Graph topology, new domain module, trust/data model changes |
| Stack | `docs/STACK.md` | Technology choice changes (requires user approval) |
| Deploy | `docs/DEPLOY.md` | Fly/Vercel/Neon/Redis/cron/env changes |
| Salvage | `docs/SALVAGE_*_PROMPT.md` | Port tranche done — update phase tracker table |
| Onboarding | `AGENTS.md`, root `README.md` | Skills list, current status, quick links |

Full layer map: [`docs/README.md`](../../../docs/README.md).

## Workflow: after shipping a feature or phase

```
- [ ] Code + tests green
- [ ] Update docs/ARCHITECTURE.md if structure or graph changed
- [ ] Update docs/README.md status table if phase/salvage tranche completed
- [ ] Update SALVAGE phase tracker (⬜ → ✅) if applicable
- [ ] Update DEPLOY.md if env vars, cron, or topology changed
- [ ] Update .env.example (not docs) for new config keys
- [ ] Bump AGENTS.md / README.md status line if materially changed
- [ ] Do NOT commit unless user asks
```

## Workflow: new runbook or guide

1. Pick the layer (see table above) — one doc, one job.
2. Use [`templates.md`](templates.md) for structure.
3. Put copy-paste commands in fenced blocks; use absolute paths only when needed for Windows clarity.
4. Cross-link related docs once; avoid circular duplication.
5. Add a row to `docs/README.md` "Doc by task" if it's a common entry point.

## Writing rules

- **Concise** — bullets and tables over prose walls; agents and humans scan.
- **Honest status** — label stub modes, deferred phases, and "scaffold only" surfaces.
- **No secrets** — placeholders in examples; reference `.env.example`.
- **Compliance** — research tooling disclaimers on product-facing docs; see `docs/COMPLIANCE.md`.
- **File size** — prefer new focused doc over bloating `MASTER_PROMPT.md`; keep skills < ~400 lines.

## What not to document here

- Generated API docs (OpenAPI at `/docs` when API runs)
- Playwright reports, test artifacts, pptx decks
- Per-commit changelogs (git history)

## Invoke

```
@.cursor/skills/quorum-docs/SKILL.md
Update docs after completing Salvage Phase F
```

## Additional resources

- Templates: [templates.md](templates.md)
- Doc index: [docs/README.md](../../../docs/README.md)
