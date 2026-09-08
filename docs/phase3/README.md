# Phase III report — working directory

M.Tech Project Report (Phase III), IIIT Dharwad. Built against the LaTeX template
supplied by the department; the preamble in `Phase3_Project_Report.tex` is a verbatim
copy of it, with `hyperref`, `pdflscape`, `siunitx`, `tikz` (plus the shared figure
styles) and `\microtypesetup{expansion=false}` appended, and two lines disabled — see
**Compiling** below for why.

```
Phase3_Project_Report.tex   the report
Myreferences.bib            Phase II bibliography + template entries + Phase III additions
figures/                    fig_*.tex   TikZ structural diagrams (hand-authored, vector)
                            fig_*.pgf   matplotlib data plots (GENERATED — do not edit)
evidence/                   generated: raw run records + tab_*.tex (do not hand-edit),
                            except tab_sota.tex / tab_isolation.tex / tab_phase4_plan.tex,
                            which are hand-authored and not overwritten by --tables-only
data/prices/                inputs: real close-price windows for the backtest
data/evidence/              inputs: evidence exported from real ingestion runs
evidence/e2e/               generated: raw Playwright JSON reports (Section 4.7 input)
```

## Figures

Split by type, on the same "never hand-type a number" discipline as the tables:

| Type | Tool | Regenerate with |
|---|---|---|
| Structural diagrams | TikZ, one `figures/fig_*.tex` per figure, `\input` into the report | edit the `.tex` |
| System architecture | TikZ **generated from the architecture spec** | `python scripts/phase3_architecture_figure.py` |
| Data plots | matplotlib **PGF backend** → `figures/fig_*.pgf`, `\input` into the report | `python scripts/phase3_figures.py` |

`fig_architecture.tex` is generated from `docs/architecture/quorum.architecture.json` —
the same typed spec that renders the repository's browsable Archify HTML diagram. The
architecture is therefore authored once and rendered twice, so the report cannot drift
from the diagram the repo ships. The generator reuses the spec's own `pos`/`size`
coordinates, so both renderings share a layout rather than inventing two. Re-run it after
any change to the spec; **do not hand-edit `fig_architecture.tex`.**

Its only deviations from the spec are presentational: boxes are drawn at 85% of spec width
(centres unchanged) and edge labels at 4.2pt, because several labels have to sit in a
~12mm gap between columns.

**Every figure in the report is `\input` LaTeX source — there are no binary figure
assets.** The plots use matplotlib's PGF backend rather than PNG or PDF export, so they
are emitted as LaTeX drawing commands, typeset in the document's own fonts, and diff
cleanly in git. They are wrapped in `\resizebox{\textwidth}{!}{...}` at the call site.

`phase3_figures.py` reads `evidence/runs.jsonl` and aggregates it through
`scripts/phase3_harness/scoring.py` — the same code path that produces the LaTeX tables —
so a plotted number cannot disagree with a tabulated one. Re-run it after any new
experiment run. It is slow (~1 min): the PGF backend shells out to LaTeX to measure text.

Each TikZ file contains a complete `figure` environment with its own caption and label,
so the report just `\input`s it. Preamble styles (`analyst`, `trust`, `debate`, `risk`,
`pm`, `flow`, `lbl`) live in the report's `\tikzset` block; colour coding is consistent
across all five diagrams.

**Deliberately not drawn: a reliability diagram.** With a near-constant recommended
action, a predicted-versus-realised plot would look like a calibration result while
measuring only the HOLD-band rate. `fig_conviction.pgf` replaces it — conviction spread
plus assigned confidence band per arm, which shows the effect the trust layer actually
had.

### The one raster exception

`figures/fig_war_room.png` is a screenshot of the running product, so it cannot be a
vector drawing — it is the only binary asset in the report. It is **not** in the repo yet;
`figures/fig_war_room.tex` wraps it in `\IfFileExists`, so the report still compiles
without it and prints a visible "Figure asset missing" box naming the path rather than
silently dropping the figure.

To supply it: capture the War Room on production and save to
`docs/phase3/figures/fig_war_room.png`. No script can do this unattended —
`/war-room/[runId]` is behind Clerk on production, and enabling dev-auth there to let
Playwright in would violate the project's own rule against stub/dev flags in production.

**Capture a completed run, not one in flight.** The figure earns its place by showing a
claim expanded to the evidence span it cites; a `PENDING` run shows an empty trust panel
and 0% conviction, which demonstrates the streaming UI but not the provenance claim. The
current caption is written for an in-flight frame — if you supply a completed run, rewrite
it to describe the claims and their evidence spans.

## Framing

Phase II described `financial-data-ingestion` (Flask, JWT/RBAC, TimeGAN). Phase III's
final product is **this** repository — Quorum — a re-architecture, not an increment. The
report is written that way: Phase II's system asserted conviction rather than evidencing
it, could not survive a restart mid-run, and enforced tenancy in application code. Those
three limitations motivate the Phase III system, which is then evaluated.

`Phase3_Project_Presentation.pptx` in the old repo is **stale** — it still describes the
Flask/React-18 stack. Regenerate the deck from this report, don't reuse it.

## Reproducing the results

Everything in `evidence/` is generated. Nothing in Section 4 of the report should be a
number typed by hand.

```bash
# 1. Offline, free, deterministic. Stub LLM + synthetic evidence + synthetic prices.
#    Exercises the pipeline contract (provenance, ablation mechanics), NOT model quality.
python scripts/phase3_experiments.py

# 2. Real forward returns. Requires network; run once, then re-run step 1 or 3.
python scripts/phase3_fetch_prices.py --trade-date 2026-06-01

# 3. Reportable configuration: live LLMs + real prices + real ingested evidence.
#    Costs money — 20 tickers x 4 arms is 80 runs.
python scripts/phase3_experiments.py --live \
    --evidence-dir docs/phase3/data/evidence
```

Useful flags: `--limit N` (first N tickers), `--arms full,no_trust` (subset),
`--panel my_panel.json`, `--trade-date YYYY-MM-DD`, and `--tables-only` (re-emit the
LaTeX tables from an existing `summary.json` without re-running 80 analyses).

### Ablation arms

| Arm | Differs from the production graph by |
|---|---|
| `full` | nothing — faithful reconstruction of `quorum/agents/graph.py` |
| `no_trust` | credibility scorer and contradiction detector removed; a neutral band is injected so conviction passes through unadjusted |
| `no_debate` | bull/bear researchers removed; analysts feed the trader directly |
| `no_trust_no_debate` | both of the above |

Arms are built in `scripts/phase3_harness/arms.py`. Production code is never edited to
run an experiment, so `quorum/agents/graph.py` stays the single description of the
shipped system.

### End-to-end verification (Section 4.7)

The Playwright suite is the evidence for Section 4.7. It is run in the same
configuration CI uses — `CI=true` switches the harness onto a **production build**
(`next build && next start`). This is not optional: under `next dev` a cold compile of
the dynamic `/war-room/[runId]` route was measured at **26 s**, past the suite's 15 s
assertion timeout, and the run-detail assertions fail for reasons unrelated to the
system under test.

```bash
# Prerequisites: docker compose up -d postgres redis, then in separate shells
QUORUM_LLM_STUB=1 QUORUM_INGESTION_STUB=1 uvicorn quorum.main:app --port 8000
QUORUM_LLM_STUB=1 QUORUM_INGESTION_STUB=1 arq quorum.workers.settings.WorkerSettings

cd frontend
E=../docs/phase3/evidence/e2e      # use an ABSOLUTE path: PLAYWRIGHT_JSON_OUTPUT_NAME
                                   # resolves relative paths against e2e/, not frontend/

CI=true PLAYWRIGHT_JSON_OUTPUT_NAME=<abs>/local-smoke.json \
  npx playwright test --config=e2e/playwright.config.ts --reporter=list,json \
  e2e/specs/smoke.spec.ts e2e/specs/compliance.spec.ts e2e/specs/navigation.spec.ts \
  e2e/specs/home-marketing.spec.ts e2e/specs/alerts.spec.ts e2e/specs/pricing.spec.ts \
  e2e/specs/watchlists.spec.ts e2e/specs/settings.spec.ts e2e/specs/settings-audit.spec.ts

CI=true PLAYWRIGHT_JSON_OUTPUT_NAME=<abs>/local-journey.json \
  npx playwright test --config=e2e/playwright.config.ts --reporter=list,json \
  e2e/specs/war-room*.spec.ts e2e/specs/journal-*.spec.ts \
  e2e/specs/previous-runs.spec.ts e2e/specs/ingestion-api.spec.ts e2e/specs/reports-api.spec.ts

# Read-only smoke against the live Vercel + Fly deployment.
PLAYWRIGHT_JSON_OUTPUT_NAME=<abs>/deployed-smoke.json \
  npx playwright test --config=e2e/playwright.deployed.config.ts \
  --project=deployed-chromium --reporter=list,json

cd .. && python scripts/phase3_e2e_evidence.py   # -> evidence/tab_e2e.tex, e2e_summary.json
```

`globalSetup` runs `scripts/e2e_prepare.py --write-env`, which seeds the E2E org and
writes `frontend/.env.e2e.local`. Fixture addresses must **not** use an RFC 6761
special-use TLD (`.local`, `.test`, `.invalid`): `email-validator` rejects them, so any
endpoint validating a recipient fails on the fixture rather than on its own logic. They
use `@e2e.example.com`.

Result as of 2026-09-08 — local smoke 15/17 pass + 1 flaky + 1 fail, local journey 22/22,
deployed smoke 9/9. The one open failure (watchlist creation) passes in isolation and in
pairs and fails only inside the full smoke run on the dev machine; the API path was
verified correct by hand. See Section 4.7.

### Honesty rules the harness enforces

Every record in `runs.jsonl` carries `llm_mode`, `evidence_source` and `price_source`,
and those values are printed into `tab_experiment_config.tex`. A stub-mode or
synthetic-evidence run must be labeled as such wherever its numbers appear — it
demonstrates that the pipeline holds its contracts, not that the models are accurate.

## Live run, 2026-09-08 (live LLMs + historical prices + REAL ingested evidence)

Corpus: 434 evidence items over 20 tickers exported by `scripts/phase3_export_evidence.py`.
Yahoo Finance (120), SEC EDGAR (105) and news (89) are genuinely real. **Social (120) is
entirely labeled `[STUB]`** — Reddit and StockTwits both return HTTP 403, and the adapter
falls back to labeled synthetic posts. So 72% of the corpus is real, and the sentiment
analyst worked from synthetic input. Section 4 must say so.

**Complete: 80 runs, 0 failures, $3.74 metered.** All four arms, n=20 each:

| Arm | Actions | Bands | Claims | Cited | Ev./claim | Mean $\kappa$ | Contra./run | Correct | p50 | $/run |
|---|---|---|---|---|---|---|---|---|---|---|
| full | HOLD ×20 | low 16, med 4 | 865 | 100% | 1.86 | 0.285 | 1.85 | 10/20 | 199s | 0.0596 |
| no_trust | HOLD ×17, BUY ×3 | high ×20 | 865 | 100% | 1.83 | 0.513 | 0.00 | 12/20 | 208s | 0.0582 |
| no_debate | HOLD ×19, BUY ×1 | med 14, low 6 | 546 | 100% | 1.83 | 0.347 | 1.20 | 10/20 | 209s | 0.0350 |
| no_trust_no_debate | HOLD ×15, BUY ×5 | high ×20 | 545 | 100% | 2.02 | 0.499 | 0.00 | 11/20 | 490s | 0.0341 |

### The central finding: the trust layer is mis-tuned and collapses the output

Real evidence did **not** change the all-HOLD behaviour — so the earlier hypothesis that
synthetic evidence caused it was wrong. Two concrete defects explain it, both measurable:

1. **The confidence-band thresholds are unreachable.** `_confidence_band` needs
   score ≥ 0.70 for "high" and ≥ 0.45 for "medium", where score = mean credibility −
   contradiction penalty. Measured aggregate credibility on real evidence is
   **mean 0.602, max 0.652**. With the typical ~2 medium contradictions (−0.24) the score
   sits near 0.36, below the medium floor. "high" would require credibility ≥ 0.94, which
   the scorer's own weighting cannot produce for a realistic mixed-source corpus. The
   thresholds were set against an assumed credibility scale the scorer never reaches.
2. **One contradiction is fabricated by construction.** In `find_contradictions`, the
   bull-vs-bear entry uses `_severity_from_gap(max(gap, 0.7))`. That floor forces severity
   to at least *medium* regardless of the measured lean gap — an automatic −0.12 penalty
   on every run that has a debate at all, rather than a detected conflict.

The `no_debate` arm isolates defect 2 cleanly: removing the debate drops contradictions
from 1.85 to 1.20 per run — the unconditional bull/bear entry — and the band flips from
16/20 low to 14/20 medium as a direct result, with conviction recovering 0.285 → 0.347.
Both no-trust arms sit at 100% *high* band by construction (injected), and both emit BUY
calls the full system never does.

Consequence: band pinned low → conviction × 0.75 → and, more importantly, the PM prompt
says the evidence is weak, so it always holds. Mean conviction falls 0.513 → 0.285 (−44%)
between `no_trust` and `full`.

**Accuracy (10/20 vs 12/20) is not a result.** With a near-constant output and n=20 it
carries no signal; report it as such and do not compute significance theatre on it.

### Tenant isolation: verified, with a caveat that matters for deployment

Probed directly against Postgres — 23 API keys across 23 orgs, `app.current_org_id` set to
one org, same unqualified `SELECT count(*) FROM api_keys` under two roles:

| Role | Superuser | Rows visible | Isolation |
|---|---|---|---|
| `quorum` (local app role) | yes | 23 of 23 | **bypassed** |
| `rls_probe` (non-superuser) | no | 1 of 23 | enforced |

The policy is correct — every tenant table has `relrowsecurity` and `relforcerowsecurity`
set with an `org_isolation` policy. But **PostgreSQL exempts superusers and `BYPASSRLS`
roles from RLS**, and `FORCE ROW LEVEL SECURITY` extends enforcement to the table *owner*,
not to a superuser. So the whole scheme is inert if the app connects as a superuser.

Two consequences:

- **Deployment check required:** confirm the production (Neon) role is neither superuser
  nor `BYPASSRLS`. This is not verifiable from the migrations.
- **`tests/test_rls.py` cannot do its job locally.** docker-compose provisions `quorum` as
  a superuser, so 2 of its 3 cases fail there — not because the policy is wrong but
  because the role bypasses it. A test that can't distinguish a correct policy from an
  absent one needs a dedicated non-superuser role for the test database.

Full suite: **273 of 279 pass**. The 4 non-RLS failures are environment-dependent
(social providers returning 403; report/billing paths needing absent service credentials).

### Durability: verified by fault injection

`python scripts/phase3_durability_check.py` (needs `docker compose up -d postgres` and
`DATABASE_URL`). Runs the production graph to its HITL interrupt, destroys the compiled
graph *and* the connection pool, rebuilds from nothing, and resumes the same thread:

| Measure | Result |
|---|---|
| Nodes before interrupt | 15 |
| Interrupted before | `portfolio_manager` |
| Claims at interrupt / after restart | 11 / 11 |
| Nodes run on resume | `portfolio_manager` only |
| Pre-interrupt nodes replayed | **none** |
| Completed after resume | yes |

State was restored, not replayed. Result is written to `evidence/durability_check.json`.

Runs in stub mode — durability is a property of the checkpointer, not the models, so it
costs nothing. **Windows caveat:** psycopg's async driver cannot run on the default
ProactorEventLoop; `graph_runtime` catches that and silently falls back to `MemorySaver`,
so a Windows dev machine loses durability without saying so. The script sets
`WindowsSelectorEventLoopPolicy` to work around it.

### What is reportable from this run

- **Provenance holds on real evidence under live models**: 100% of claims cited across
  every arm, 1.83–1.86 evidence refs per claim.
- **The debate's cost is quantified**: 43.3 vs 27.2 claims per run for +70% cost
  ($0.0596 vs $0.0350) and modestly higher latency.
- **The trust layer has a large, measurable, and currently harmful effect on conviction.**
- Cost and latency figures are Anthropic-metered only; the four analyst nodes run on NIM,
  which is credit-metered and recorded as zero.

## Earlier live run, 2026-09-08 (live LLMs + historical prices + SYNTHETIC evidence)

Archived in `evidence/archive_synthetic_evidence_run/`. Retained because comparing it with
the real-evidence run above is what established that evidence quality was *not* the cause
of the collapsed output.

80 runs, 1 failure, $3.25 metered (Anthropic only — NIM is not metered), 2.7h wall.

| Arm | Claims | Cited | Ev./claim | Mean $\kappa$ | Contra./run | Acc. | Brier | ECE | p50 | $/run |
|---|---|---|---|---|---|---|---|---|---|---|
| full | 843 | 100% | 1.73 | 0.197 | 3.25 | 50.0% | 0.320 | 0.303 | 138s | 0.0514 |
| no_trust | 857 | 100% | 1.75 | 0.429 | 0.00 | 60.0% | 0.264 | 0.194 | 149s | 0.0506 |
| no_debate | 513 | 100% | 1.65 | 0.248 | 2.10 | 47.4% | 0.321 | 0.225 | 106s | 0.0294 |
| no_trust_no_debate | 529 | 100% | 1.64 | 0.423 | 0.00 | 55.0% | 0.253 | 0.269 | 101s | 0.0311 |

### The accuracy and calibration columns above are NOT reportable. Do not put them in Section 4.

The action distribution explains why:

| Arm | Actions |
|---|---|
| full | HOLD ×20 |
| no_trust | HOLD ×18, BUY ×2 |
| no_debate | HOLD ×15, BUY ×3, SELL ×1 |
| no_trust_no_debate | HOLD ×15, BUY ×5 |

The full system emitted **HOLD on all 20 tickers**. "50% accuracy" is therefore just the
rate at which \|5-day return\| < 3% (10 of 20 names), not a measure of discrimination.
The between-arm differences come from two or three incidental BUY calls and are far
inside sampling noise at n=20. Brier and ECE computed on top of a near-constant output
measure nothing either.

The cause is structural, not a bug: **evidence is synthetic**, seeded from the ticker
symbol, so it has no relationship to the realised forward return. Predictive accuracy at
chance level is the *expected* result and cannot be improved by any amount of re-running.
Section 4.2 and 4.3 need a run with `--evidence-dir` pointing at evidence exported from
real ingestion; nothing else will make those two subsections truthful.

### What this run does establish (all reportable)

- **Provenance holds under live models.** 2,742 claims across 80 runs, 100% carrying at
  least one evidence id, 1.64–1.75 refs per claim. The schema constraint is doing real
  work, not being satisfied trivially.
- **The debate materially increases evidence production**: 843 vs 513 claims (+64%) for
  +75% cost and +30% latency — a real, quantified engineering tradeoff.
- **The trust layer moves conviction substantially**: 0.429 → 0.197 mean, and surfaces
  3.25 contradictions per run that the ablated arm never sees.
- **Conviction is systematically depressed.** Every calibration bucket has a large
  negative gap (−0.326 in the dominant bucket). Whether that is genuine miscalibration in
  Eq. 2's β/λ constants — which were chosen a priori and never fitted — or an artifact of
  the synthetic evidence cannot be separated until the real-evidence run exists. State it
  as an open question, not a finding.
- **Robustness**: 1 of 80 runs failed on a structured-output validation error
  (`RiskCommitteeOutput` missing `stance`), a 1.25% node-level failure rate worth
  reporting honestly.

## Earlier baseline run (stub / synthetic — pipeline validation only)

80 runs, 0 failed, 20 decidable cases per arm:

| Arm | Claims | Cited | Mean $\kappa$ | Contra./run | Acc. | Brier | ECE |
|---|---|---|---|---|---|---|---|
| full | 220 | 100% | 0.352 | 2.80 | 60.0% | 0.298 | 0.248 |
| no_trust | 220 | 100% | 0.655 | 0.00 | 60.0% | 0.241 | 0.130 |
| no_debate | 140 | 100% | 0.438 | 1.80 | 60.0% | 0.265 | 0.217 |
| no_trust_no_debate | 140 | 100% | 0.655 | 0.00 | 60.0% | 0.241 | 0.130 |

Three things to carry into the write-up:

1. **Decision accuracy is identical across all four arms, by construction.** The stub LLM
   seeds the PM rating from the ticker alone, so the recommended action cannot vary with
   topology. Stub mode validates the provenance contract and the conviction-adjustment
   mechanics; it says nothing about accuracy. The Section 4.3 ablation needs `--live`.
2. **The trust layer is doing something large and measurable:** mean conviction falls
   0.655 → 0.352 once credibility and contradiction detection are applied, and 2.8
   contradictions per run are surfaced that the ablated arm never sees.
3. **Calibration is currently worse with the trust layer, not better** (ECE 0.248 vs
   0.130), and every bucket's gap is negative — the adjusted system is *under*confident
   against a 60% hit rate. Do not paper over this. Either it survives the live run and
   becomes an honest finding about the $\beta$/$\lambda$ constants in Eq. 2 being too
   aggressive, or it is a stub-mode artifact and disappears. Both are reportable; guessing
   which before the live run is not.

## Production defects found while building this evaluation

All found by running the system for real, not by reading it. Fixed ones are committed;
the rest are open.

| # | Defect | Status |
|---|---|---|
| 1 | Every model in `TIER_ROUTES` had been retired by its provider (404/410) — live runs failed through all tiers | **fixed** — repointed to verified models |
| 2 | `_build_chat_model` always sent `temperature`; Claude 4.6+ rejects it with a 400 | **fixed** — omitted for those models |
| 3 | SEC `_find_first_match` discarded a pattern when its first hit fell inside `skip`, so a table-of-contents section appeared to have no end marker and swallowed the whole filing — 10-Q/10-K evidence was TOC page numbers, not MD&A | **fixed** — searches past `skip`; extraction now yields the real 21.5k-char MD&A |
| 4 | `CLAUDE.md` claimed an ivfflat cosine index on `evidence.embedding`; no migration creates one | **fixed** — docs corrected |
| 5 | Trust layer mis-tuned: unreachable band thresholds + unconditional bull/bear contradiction | **open** — Phase IV wk 5, deliberately not changed mid-evaluation |
| 6 | `tests/test_rls.py` cannot verify isolation against the default local Postgres (superuser role) | **open** |
| 7 | `get_cached` sits outside the ingestion retry `try`, so a Redis outage takes down ingestion rather than degrading to uncached fetches | **open** |
| 8 | 1 run in 80 failed on a `RiskCommitteeOutput` schema validation error (1.25% node failure rate) | **open** |
| 9 | No request timeout on LLM calls — a stalled provider call hangs the run indefinitely (observed: 12 min with no progress mid-panel, required a kill and `--resume`) | **open** |
| 10 | `init_analysis_graph_runtime` silently falls back to `MemorySaver` when the Postgres checkpointer fails to open (e.g. Windows event-loop incompatibility) — durability is lost with only a warning log | **open** |
| 11 | `MeResponse.email` was typed `EmailStr`, so `GET /api/v1/auth/me` re-validated an already-persisted address and returned **HTTP 500** for any user under an RFC 6761 reserved TLD. The frontend resolves org context there, so the whole authenticated UI silently fell back to its signed-out state while every other API call succeeded | **fixed** — plain `str` on the response model; validation stays on input |
| 12 | War Room claims polling stops the moment a run reports `completed`, so a run finishing inside one 5 s interval leaves the last empty response cached — the Trust panel stayed blank despite 18 claims existing, until a manual reload. This is the provenance differentiator failing in the live-watch path | **fixed** — refetch once on the terminal transition |
| 13 | The serwist service worker shipped with `defaultCache`, whose trailing cross-origin NetworkFirst rule cached **authenticated, org-scoped API responses** in the browser and replayed them on any slow network. RLS confines the query in the database; a browser cache can still hand a stale org-scoped response to a later reader | **fixed** — `/api/` excluded from runtime caching |
| 14 | The E2E Clerk bypass was honoured by `middleware.ts` but not by the client auth context, so components gating on `isSignedIn` rendered their signed-out branch while API calls authenticated fine via the dev token | **fixed** — both layers share `isClerkClientEnabled()` |
| 15 | Watchlist creation E2E case fails intermittently inside the full smoke run but passes in isolation and in pairs; API path verified correct by hand, not reproduced on the CI runner | **open** — environment-sensitive flake, needs a run under instrumentation |

Defects in the tests themselves, found the same way (all **fixed**): an ambiguous
`getByRole("button", {name: "Create"})` that matched two controls; a PDF assertion reading
`response.body()` of a browser-managed download (always empty — the payload was a valid
5.5 kB PDF throughout); and a journal calibration assertion requiring measured outcomes
the E2E fixture never seeds.

## Outstanding work

- [x] Prose for all sections + abstract. Report compiles clean at 45 pages, no TODOs left.
- [x] Export real evidence into `data/evidence/<TICKER>.json` (434 items, 20 tickers).
- [x] Real-evidence live ablation run.
- [x] Tenant isolation probe and durability fault-injection check.
- [ ] **Verify every Phase III bibliography entry against the published record** — they are
      seeded from memory, not checked. Do this before submission; see the header comment in
      `Myreferences.bib`.
- [x] Figures: 7 of 8 done — graph topology, Phase II→III architecture delta, evidence ER
      diagram, request vs. agent path, flywheel (TikZ), plus cost/output and conviction
      plots (matplotlib). All appear in the List of Figures and are cross-referenced.
- [ ] **War Room screenshot** — the one remaining figure. Needs the frontend + API running
      with a completed run whose claims expand to evidence spans. Decide: local
      (`docker compose up`, both services, seeded run) or production
      `quorum.intelliforge.tech`? If production, check the frame carries no real org data
      before it goes in a submitted report.
- [ ] Phase IV Gantt — currently a table (`tab_phase4_plan.tex`), which reads fine. Convert
      to a TikZ chart only if a mentor asks.
- [ ] Confirm the report title and the Phase-II-to-Phase-III framing with the mentors.
- [ ] Regenerate `Phase3_Project_Presentation.pptx` — the existing deck in the old repo
      describes the retired Flask/React-18 stack.
- [ ] Re-run `--tables-only` once the final arm completes, so the tables match `runs.jsonl`.
- [x] End-to-end verification (Section 4.7): local smoke, local journey and deployed smoke
      run for real; `tab_e2e.tex` generated by `scripts/phase3_e2e_evidence.py`. Surfaced
      defects 11-15.
- [ ] **Close the watchlist E2E flake (defect 15)** — passes alone, fails in the full smoke
      run on the dev machine. Re-run under instrumentation, or on a clean runner, before
      quoting a 100% local pass rate anywhere.
- [ ] **Seed measured outcomes in `scripts/e2e_prepare.py`** so the journal calibration
      assertion tests the chart rather than accepting the empty state.
- [ ] E2E coverage gaps named in Section 4.7 and not yet addressed: one browser engine, one
      desktop viewport, no visual-regression baseline, no accessibility assertions, and no
      authenticated journey against the deployed system.

## Compiling

```bash
cd docs/phase3
pdflatex Phase3_Project_Report && bibtex Phase3_Project_Report \
  && pdflatex Phase3_Project_Report && pdflatex Phase3_Project_Report
```

Builds clean on the local MiKTeX (16 pages as of the skeleton). Two deliberate
deviations from the supplied template preamble, both commented in place:

1. **`nicematrix` disabled.** Unused here, and the installed version demands a newer
   LaTeX format than this MiKTeX provides — it aborts the build as soon as any booktabs
   table is present. Run `mpm --update` and re-enable if a `NiceTabular` is ever needed.
2. **The preamble's `\bibliographystyle{plainnat}` disabled.** The template sets a style
   there *and* `\bibliographystyle{IEEEtran}` before `\bibliography`. BibTeX rejects the
   second ("Illegal, another \bibstyle command") and silently keeps `plainnat`, so the
   IEEE numeric format the template asks for never took effect. Worth telling the mentors
   — the same defect is in the Phase II report.

**Always run the full four-pass cycle, and never run `bibtex` against a stale `.aux`.**
If a `pdflatex` pass is interrupted, the `.aux` it leaves behind has no `\citation` /
`ibdata` / `ibstyle` entries; `bibtex` then reports "I found no \citation
commands" and **truncates `.bbl` to zero bytes**, silently dropping the whole reference
list from the next build. Recovery is to delete `.aux .bbl .toc .lot .lof .out` and run
the cycle from clean. Page count only settles after the fourth pass (41 -> 43 -> 45).

`sttools` had to be installed for `stfloats` (`mpm --update-db && mpm --install sttools`).
BibTeX still reports "I found no \citation commands" — expected until the prose adds
`\cite` calls.
