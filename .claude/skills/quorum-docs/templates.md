# Documentation Templates

Use with [quorum-docs/SKILL.md](SKILL.md). Copy sections as needed; delete unused headings.

---

## Runbook template (`docs/*.md`)

```markdown
# Title — One-line purpose

## Topology / context
[Diagram or 3–5 bullet context]

## Prerequisites
- Tooling, access, env vars (link `.env.example`)

## Steps
1. Command with explanation
2. Verification step

## Rollback
[How to undo]

## Troubleshooting
| Symptom | Likely cause | Fix |
|---------|--------------|-----|
```

---

## Architecture delta template (append to `docs/ARCHITECTURE.md`)

```markdown
## [Feature name]

**Added:** YYYY-MM-DD

| Component | Path | Responsibility |
|-----------|------|----------------|
| ... | ... | ... |

**Data flow:** [2–4 sentences or ascii diagram]

**API surface:** [routes or events]

**Tests:** [test file paths]
```

---

## Salvage phase completion note (update `SALVAGE_*_PROMPT.md` tracker)

```markdown
| Phase | Name | Status | Notes |
|-------|------|--------|-------|
| X | ... | ✅ Done | [commit or PR ref], tests: `tests/test_*.py` |
```

Also update `docs/README.md` status table.

---

## README status blurb (root `README.md`)

```markdown
## Status

**[Phase / milestone]** — [one sentence of what's shipped].

Salvage: [A–E done | F next]. Production: [link DEPLOY.md].
```

Keep in sync with `docs/README.md`.
