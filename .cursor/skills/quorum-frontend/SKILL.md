---
name: quorum-frontend
description: Next.js 15 product UI for Quorum — War Room streaming, Trust/Provenance panel, Decision Journal, watchlists, and Stripe billing. Use when building React components, SSE hooks, or authenticated app pages.
---

# Quorum Frontend

## App routes

```
app/
├── (marketing)/page.tsx          # landing + SEO
├── (marketing)/llms.txt/route.ts
├── (app)/dashboard/page.tsx
├── (app)/runs/[id]/page.tsx      # War Room
├── (app)/journal/page.tsx        # Decision Journal
├── (app)/watchlists/page.tsx
├── (app)/settings/{org,billing,keys}/page.tsx
└── (app)/reports/[id]/page.tsx
```

## War Room components

- `AgentStepFeed` — streaming claims per analyst
- `DebatePanel` — bull/bear + risk committee rounds
- `ConfidenceMeter` — live conviction gauge
- `StubModeBanner` — when `run.mode === "stub"`

## Trust panel

Click thesis sentence → `ProvenanceDrawer` highlights `evidence.span` + source link.

Use TanStack Query: `useClaims(runId)`, `useEvidence(evidenceId)`.

## Decision Journal

- Table: ticker, action, conviction, decided_at, outcome (green/red), horizon return
- Chart: rolling hit-rate + calibration (recharts or similar)
- **Build early** — retention hook per MASTER_PROMPT

## Streaming hook

```typescript
export function useRunStream(runId: string) {
  return useEventSource(`/api/v1/runs/${runId}/stream`, {
    onMessage: (e) => dispatch(parseRunEvent(JSON.parse(e.data))),
  });
}
```

## Auth

Clerk orgs — `useOrganization()`, pass token to FastAPI via `Authorization: Bearer`.

## References

- SSE patterns: `social-media-agency/.cursor/skills/agency-realtime/SKILL.md`
- Next.js + FastAPI monorepo: `fpna-insights-pro/.cursor/skills/fpna-nextjs-dashboard/SKILL.md`
- Prior agent UI: `financial-data-ingestion/frontend/` (`TradingAgentsAnalysis.tsx`)

## Compliance

Watermark + disclaimer on shared report views. Expiring share links from API.
