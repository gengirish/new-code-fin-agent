# Competitive strategy plan: calibration, data, MCP, monitoring

Execution plan for the four strategic moves from the December 2026 competitive analysis. Read
with [COMPLIANCE_POSITIONING.md](COMPLIANCE_POSITIONING.md) (the pitch) and
[YC_GO_TO_MARKET.md](YC_GO_TO_MARKET.md) (outreach). Effort estimates assume one engineer.

| # | Move | Why it matters competitively | Effort | Clock-time bottleneck |
|---|------|------------------------------|--------|------------------------|
| 4 | Publish calibration numbers | No competitor claims a tracked hit rate; the flywheel is unproven until it has numbers | 3–4 wks build | **3+ months** of forward outcomes |
| 5 | Bring-your-own data connectors | Closes the data-depth gap vs AlphaSense and Marvin without licensing content | 2 wks (uploads) + 2 wks per vendor | Vendor partner agreements |
| 6 | Quorum as an MCP server | Turns "we already have Claude" from an objection into a channel | 2–3 wks | None |
| 7 | Monitor Brightwave and AllMind | They are the only competitors aimed at the same buyer with decision-grade output | 1 day setup, 2 hrs/month | None |

**Order:** start the forward track record in 4 first (only elapsed time fixes it), then the
API-key work that 6 depends on, then 6 and the upload connector in parallel.

---

## 4. Publish calibration numbers

### 4.1 Where we actually are

The live Phase III experiment (`docs/phase3/evidence/summary.json`, commit `bc19f2b`) is the
only real calibration data, and **it is not publishable**:

| Arm | 5d accuracy | Brier | ECE | Mean conviction |
|-----|-------------|-------|-----|-----------------|
| Full system | 0.50 | **0.261** | 0.215 | 0.285 |
| No trust layer | 0.60 | 0.225 | 0.130 | 0.514 |

- A forecaster that always says 0.5 scores a Brier of 0.25. The full system scores **worse
  than that**, and the ablation without the trust layer beats the production topology.
- N = 20 tickers on a single trade date (2026-06-01). No confidence interval excludes chance.
- 5-day horizon is noise for a thesis product; we pitch IC memos, not trades.
- Conviction is not defined as a probability of anything, so a Brier score on it is loosely
  defined. The Phase III README already flags the near-constant HOLD action.

Publishing today would hand Brightwave and AllMind a slide. The plan below fixes the
measurement first and sets a go/no-go gate before anything goes on the website.

### 4.2 Define the forecast (week 1)

Make the PM emit an explicit, scoreable probability next to its rating:

- **Target:** `p_outperform` = P(ticker beats its benchmark over 3 months). Use the existing
  `benchmark_symbol` on outcomes (migration 009) and the `3m` horizon in
  `memory_service.HORIZON_DELTAS`. Keep `1m` as a secondary metric; drop 5d from marketing.
- **Changes:** PM output schema in `quorum/agents/schemas.py`, PM prompt, a `p_outperform`
  column on `decisions` (new Alembic migration), and mapping helpers in
  `quorum/domain/rating.py`. Conviction stays as the UI-facing number.
- **Stub mode:** stub runs emit a labeled deterministic `p_outperform` and are excluded from
  every published metric (filter on `run.mode`).

### 4.3 Start a forward track record now (week 1, runs for months)

A backtest has a problem a forward record does not: **the LLM's training data already contains
what happened after any historical trade date.** A backtest on 2025 dates partly measures the
model's memory. Only predictions made before the outcome exists are clean.

- **Universe:** fixed 100 tickers (S&P 500 sample stratified by the 8 sectors already in the
  Phase III panel), frozen in `quorum/evals/golden/track_record_universe.json`.
- **Cadence:** a weekly scheduled worker job runs the full graph on 25 tickers (each ticker
  every 4 weeks) in a dedicated internal org. ~100 runs/month × ~$0.06 = **~$6/month** in LLM
  cost at Phase III rates; budget for ingestion calls (Exa, news).
- **Tamper evidence:** at decision time, append `{decision_id, ticker, rating, p_outperform,
  decided_at, model routes}` to an append-only log, hash each batch, and commit the hash to a
  public GitHub repo (or OpenTimestamps). This is what makes the record credible to a skeptic.
- **Scoring:** the existing outcome job measures 1w/1m/3m. Add a nightly aggregate (Brier,
  log loss, accuracy, ECE, with bootstrap 95% CIs) through the same scoring code as
  `scripts/phase3_harness/scoring.py`, so report numbers and website numbers come from one path.
- **First readable result:** ~3 months after start for the 3m horizon; ~6 months for a sample
  big enough (≈300 matured decisions) for the CIs to mean much.

### 4.4 Post-cutoff backtest (weeks 3–6)

To have something to show before the forward record matures:

- **Dates:** only trade dates **after the training cutoff of every model on the route table**
  (`llm_tiers.py`: NIM `gpt-oss-20b`, `claude-haiku-4-5`, `claude-sonnet-5`). Look up each
  cutoff from the provider's model docs. Do not guess. That probably limits the window to a few
  months of 2026, which is still better than a contaminated year.
- **Panel:** 100 tickers × monthly dates in that window. At 200s/run, run with worker
  concurrency; at ~$0.06/run, 600 runs ≈ $36.
- **Point-in-time evidence:** enforce `published_at <= trade_date` (migration 011,
  `domain/evidence_time.py`, `tests/test_lookahead.py`). Exa historical snapshots need the
  pay-as-you-go plan (the free plan returned 403). Either upgrade, or restrict news to items
  with a reliable `published_at` and log the coverage gap.
- **Baselines (all on the same cases):** always-0.5, always-HOLD, 12-1 momentum, sector-relative
  momentum, and the four Phase III ablation arms. A result only counts if it beats the simple
  baselines, not just chance.
- **Pre-registration:** commit the metric definitions, universe, dates and the go/no-go
  thresholds to the repo **before** running. Note the commit hash on the published page.

### 4.5 Recalibration is the flywheel story (weeks 6–8)

Raw LLM conviction is rarely well calibrated. Fit an isotonic or Platt mapping from raw
`p_outperform` to realized frequency on matured outcomes, refit monthly, and version it. Then
the claim we can make is the one only Quorum can: **"calibration error went from X to Y as
outcomes accumulated."** Per-firm, this uses each org's own outcomes once it has enough of them;
before that, the global mapping from the internal track-record org.

### 4.6 Go/no-go gate and publishing (month 3+)

| Result | What we publish |
|--------|-----------------|
| Brier beats always-0.5 **and** best simple baseline, CI excludes the baseline | `/track-record` page: Brier, accuracy, reliability diagram, sample size, CIs, the losses, methodology, pre-registration hash |
| Beats chance but not baselines | Methodology and live record only, framed as "audited and improving"; lead the pitch with auditability, not accuracy |
| Worse than chance | Publish nothing; treat as a product bug and fix the PM/trust layer before any accuracy claim |

Publishing rules:

- Report forecast accuracy, **never portfolio returns.** No P&L curves.
- Get counsel to review the page against the SEC Marketing Rule (Rule 206(4)-1) before launch.
  Quorum is not an adviser, but customers may reuse the numbers in their own marketing, which
  is where hypothetical-performance rules bite. Add the "Not investment advice" footer.
- Refresh monthly from the nightly aggregate; the page states its data date.

**Done when:** forward record running weekly with public hashes; backtest pre-registered and run;
gate decision written up in this file.

---

## 5. Bring-your-own data connectors

### 5.1 Where we are

`quorum/ingestion/base.py` defines `Source.fetch(ticker, since)`; `orchestrator.py` keeps a
registry; the adapters are Yahoo, SEC EDGAR, news, social and Exa transcripts. All of them use
platform-level keys. Transcript coverage is the weakest link (PR #3 had to stop SEC filings
being stored as transcripts).

### 5.2 Three rules that shape the design

1. **Licensed data is per-org and never shared.** The Redis cache and any evidence
   reuse must key on `org_id` for licensed sources. A FactSet span fetched for org A must never
   serve org B. Add a test next to `tests/test_rls.py`.
2. **Licensed text must not leak through share links.** Shared reports and PDFs show the
   citation (vendor, document, date) but redact the licensed span unless the vendor's terms
   allow redistribution. Add `license` and `redistributable` fields to evidence.
3. **Check terms before building.** Several data vendors restrict feeding their content to
   third-party AI or creating derived works. Each connector needs either a vendor partner
   agreement or written confirmation that customer-credential access is allowed.

### 5.3 Phases

**5a. Customer uploads (2 weeks, no licensing risk; ship first).**
Boutique firms already hold broker research, expert-call notes and internal memos. Let them
upload PDFs/DOCX into a per-org document store (R2 via `infra/storage.py`), extract text with
page and paragraph offsets, embed into `evidence` with spans, and have analysts cite them like
any other source. This is AllMind's "Data Rooms" pitch, and it costs us no data contract.

**5b. Connection framework (1 week).**
- New table `org_data_connections` (org_id, vendor, encrypted credential, scopes, status,
  last_success_at) with RLS **in the same migration**.
- Envelope-encrypt credentials with a key from the secret manager; never log or return them;
  audit-log connect/disconnect events.
- A `CredentialedSource` subclass that receives credentials from the orchestrator per run, plus
  per-org rate limits.
- `Settings → Data sources` page in the frontend: connect, test, disconnect, last sync.
- Each run's evidence keeps the existing data-quality source label (migration 010) so the
  report shows which vendor each claim came from.

**5c. First vendors (2 weeks each), picked by design-partner demand.** Ask every design partner
"which data subscriptions do you pay for?" and log the answers. Default order:
1. **Quartr**: earnings-call transcripts and events, our biggest gap.
2. **Daloopa**: fundamentals where every datapoint links to its filing, which fits our
   provenance model.
3. **FactSet / S&P Capital IQ / LSEG**: business-development track first (partner programs),
   engineering only after terms are signed. Long lead time; start the conversations now.

**Done when:** one design partner runs a thesis that cites their own uploaded research and one
licensed vendor, and the shared report redacts the licensed span correctly.

---

## 6. Quorum as an MCP server

### 6.1 Prerequisite: API keys don't authenticate anything yet

`api_key_service` creates hashed keys with a `scopes` list, but `get_current_auth`
(`api/deps.py`) only resolves Clerk tokens and **nothing enforces scopes.** Fix this first
(1 week). It also unblocks the research-as-an-API revenue line in `MASTER_PROMPT.md`:
- Accept `Authorization: Bearer qk_…` in `get_current_auth`; look up by prefix, verify hash,
  set org context exactly as the Clerk path does (RLS stays unchanged).
- Define scopes: `runs:read`, `runs:write`, `journal:read`, `evidence:read`. Add a
  `require_scope()` guard beside `require_role()`.
- Record `last_used_at` and meter calls through the existing usage repository.
- Tests: wrong-org key, revoked key, missing scope, RLS isolation via key auth.

### 6.2 Server design (2 weeks)

- **Placement:** mount an MCP Streamable HTTP endpoint at `/mcp` inside the FastAPI app using
  the official `mcp` Python SDK. Tools call **services only**, like routers do.
- **Auth:** API-key bearer for the MVP (works in Claude Code, Claude Desktop config and most
  clients). Phase 2: OAuth so it can be listed as a one-click connector; check whether Clerk can
  act as the OAuth authorization server before building our own.
- **Tools (v1):**

| Tool | Scope | Notes |
|------|-------|-------|
| `start_analysis(ticker, as_of?)` | runs:write | Dispatches to Arq, returns `run_id` immediately; never holds the connection |
| `get_run_status(run_id)` | runs:read | Stage, progress, mode (`live`/`stub`) |
| `get_thesis(run_id)` | runs:read | Rating, conviction, `p_outperform`, bull/bear/risk summaries, dissent, claims with evidence spans and URLs |
| `search_journal(ticker?, since?, rating?)` | journal:read | Past decisions with outcomes |
| `get_decision(decision_id)` | journal:read | Decision, outcomes per horizon, lessons |
| `get_calibration()` | journal:read | The org's own hit rate and calibration |
| `get_evidence(evidence_id)` | evidence:read | Full span plus source metadata; licensed spans follow 5.2 rule 2 |

- **What stays out of MCP:** approving or editing a PM decision. The human-in-the-loop interrupt
  stays in the Quorum UI, so the audit trail always shows a named human approved each decision.
  This is a selling point, not a gap.
- **Every response** carries the "Not investment advice" line and the run mode; stub output is
  labeled as such.
- **Audit:** log each tool call (key id, tool, ticker) to `audit_logs`.

### 6.3 Distribution and pricing (week 3)

- Docs page with copy-paste config for Claude Code, Claude Desktop and ChatGPT developer mode.
- Apply to the Claude connectors directory once OAuth exists.
- Demo script: "Ask Claude to compare our last three NVDA theses and what we learned": answered
  from the journal, with citations, which a stand-alone chat assistant cannot do.
- MCP calls count against the per-API-call usage meter; analysis runs started via MCP count as
  runs. Include a small allowance in Pro.

**Done when:** a design partner uses Quorum from their firm's approved Claude, every call
appears in the audit log, and runs started there show up in the War Room.

---

## 7. Monitoring Brightwave and AllMind

### 7.1 What to watch, and what each signal would mean

| Signal | Where | If it happens |
|--------|-------|---------------|
| Published self-serve pricing under ~$500/mo | Pricing pages | They're coming down-market; push the free tier and the track record harder |
| Hiring "RIA", "wealth" or "advisor" sales roles | Careers pages, LinkedIn | Sales-led push into our ICP; lock in design partners with annual pricing |
| Outcome tracking, hit-rate or calibration features | Changelogs, release notes | Our moat is being copied; accelerate 4.6 or lead with the tamper-evident record |
| Compliance or books-and-records messaging | Homepage, blog | They're taking our compliance angle; publish the CCO checklist first |
| MCP server or Claude/ChatGPT connector | Changelogs, connector directories | Parity pressure on 6 |
| Funding round | Press | Expect a bigger sales team within ~2 quarters |

Also skim Anthropic's Claude for Financial Services / Financial Advisors announcements,
Hebbia's and Marvin Labs' pricing pages, and G2/Capterra reviews for both main competitors.

### 7.2 Mechanics

- **Monthly scan (2 hours):** one dated file per month in `docs/competitive/YYYY-MM.md` with
  what changed and the action taken. A scheduled cloud agent can do the diffing and draft the
  file; a human decides the response.
- **Win/loss field:** add "also evaluated" and "reason won/lost" to design-partner call notes;
  after 10 calls, summarize it here.
- **Battlecards:** one page each for Brightwave and AllMind (their pitch, honest strengths, our
  differentiators, questions to ask prospects), refreshed quarterly or after any trigger above.
- **Conference check:** where they exhibit or speak (advisor-tech and wealth-management events)
  is where our ICP is.

---

## 8. Timeline

| Weeks | Work |
|-------|------|
| 1 | Define `p_outperform` (4.2); start forward track record (4.3); set up monitoring (7) |
| 1–2 | API-key auth and scopes (6.1) |
| 2–4 | MCP server v1 (6.2) ‖ customer uploads (5a) |
| 3–6 | Pre-register and run post-cutoff backtest (4.4); connection framework (5b) |
| 5–8 | Recalibration (4.5); first vendor connector (5c); MCP docs and distribution (6.3) |
| Month 3+ | First 3m forward results; go/no-go gate (4.6); battlecard refresh |

## 9. Open decisions

- **Exa plan:** upgrade to pay-as-you-go for point-in-time snapshots, or accept news coverage
  gaps in the backtest?
- **Legal review:** budget for counsel on the track-record page (Marketing Rule) and on vendor
  terms for 5c.
- **Public tamper-evidence:** OK to publish hashed decisions in a public repo from day one?
- **Vendor order:** confirm after asking design partners what they subscribe to.
