# QUORUM: WEEKLY TECHNICAL LOGBOOK & PROJECT DIARY

**Project Title:** Quorum: A Provenance-Bound Multi-Agent System for Auditable and Calibrated Equity Research Theses

**Student Name:** Girish Basavaraj Hiremath

**Registration / Roll No:** 24MDA030

**Supervisor / Guide:** Dr. Anushree Kini, Department of Data Science and Artificial Intelligence, IIIT Dharwad

**Industry Mentor:** Kiran R K, Senior Product Owner II, MCO (My Compliance Office), Hyderabad

**Academic Period:** Semester 3 – Project Phase 3 Evaluation (9 Credits)

---

## Week 1–2: Phase II Post-Mortem, Gap Analysis and Phase III Scoping

- **Objective:** Establish why the Phase II platform, although functional, could not
  produce *defensible* analysis, and convert that finding into a bounded Phase III scope.

- **Tasks Planned & Executed:**

    - Audited the Phase II deliverable end to end and isolated three structural gaps:
      claims were not bound to evidence, conviction was self-reported rather than
      calibrated, and execution was neither durable nor genuinely tenant-isolated.

    - Reviewed related work across four areas: LLM agents for financial analysis
      (TradingAgents, FinAgent), attribution and citation faithfulness in generated text,
      confidence calibration in LLM systems, and durable execution with multi-tenant
      isolation.

    - Performed a gap analysis showing that no surveyed system enforces claim-level
      provenance as a generation-time constraint while also calibrating conviction against
      source quality.

    - Fixed the target user as boutique investment firms (2–50 people) — institutional
      regulatory obligations without an institutional research-engineering function.

    - Authored `MASTER_PROMPT.md` as the product and build specification, dividing the work
      into numbered phases with explicit non-goals (no trade execution, no robo-advisory,
      no model training).

- **Key Challenges & Solutions:**
    - *Challenge:* Deciding between extending the Phase II codebase and re-architecting it.
    - *Solution:* Established that all three gaps are properties of the type system, the
      schema and the execution substrate, not post-processing steps — a retrofit was
      therefore shown to be impossible, and the phase was scoped as a re-architecture.

    - *Challenge:* Deciding the fate of Phase II components with no path into the new model.
    - *Solution:* Retired the TimeGAN synthetic-scenario generator (its outputs cannot be
      bound to source evidence) and the bespoke JWT/OAuth stack (replaced by a single
      external identity provider), and recorded both retirements as explicit scope
      exclusions rather than silent omissions.

---

## Week 3: Provenance-First Data Model, Migrations and Row-Level Security

- **Objective:** Build the storage substrate that makes claim-level auditability a
  structural property of the database rather than a logging convention.

- **Tasks Planned & Executed:**

    - Designed first-class relations — `evidence`, `claims`, `claim_evidence`, `decisions`,
      `outcomes`, `lessons` — so that provenance is a queryable join, not a log line.

    - Modelled each evidence row with its source, the exact cited region (filing item,
      article, post), extracted content, and retrieval timestamp.

    - Gave every tenant table an `org_id UUID NOT NULL` column and shipped PostgreSQL
      Row-Level Security policies in the same Alembic migration as the table they protect.

    - Made the schema Alembic-only: no `create_all()` at runtime, and no unauthenticated
      setup or seed endpoints.

    - Added `pgvector` `vector(1536)` embedding columns on `evidence` and `lessons`.

    - Made `audit_logs` append-only, covering decision finalisation, report sharing, member
      invitation, API key creation and data export.

- **Key Challenges & Solutions:**
    - *Challenge:* Application-level tenant filters hold only as long as every future query
      remembers them, and fail silently when one does not.
    - *Solution:* Moved isolation into the database with RLS keyed by `org_id`, with the
      session context (`SET app.current_org_id`) set once in the request and worker
      middleware so that repositories never manage it themselves.

---

## Week 4: Multi-Source Ingestion with Provenance Spans

- **Objective:** Ingest market, regulatory, news and social data such that every retrieved
  item arrives as a citable evidence row.

- **Tasks Planned & Executed:**

    - Implemented source adapters behind a common interface for Yahoo Finance (OHLCV and
      fundamentals), SEC EDGAR filings, news providers, and social platforms
      (Reddit, StockTwits).

    - Built an ingestion orchestrator coordinating the adapters, with a Redis cache layer
      and per-source rate limiting.

    - Normalised heterogeneous payloads into the unified evidence schema with source type,
      cited region and retrieval timestamp preserved.

    - Assembled the experimental corpus: 434 evidence items across twenty equities —
      Yahoo Finance (120), SEC EDGAR (105), news (89), social (120).

- **Key Challenges & Solutions:**
    - *Challenge:* News feeds returned RFC 2822 dates that crashed the ingestion path and
      stalled analysis runs.
    - *Solution:* Added tolerant date parsing across formats with the failure surfaced
      rather than swallowed.

    - *Challenge:* Both social providers returned HTTP 403 for the duration of the project.
    - *Solution:* Fell back to explicitly labelled synthetic posts and stated in the
      results that the sentiment channel rests on stub data — bounding the claim rather
      than concealing it.

---

## Week 5: Fixed-Topology Multi-Agent Analysis Graph

- **Objective:** Implement a thirteen-agent LangGraph topology in which every node emits
  typed claims carrying at least one evidence reference.

- **Tasks Planned & Executed:**

    - Wired the fixed pipeline: four analysts (fundamentals, sentiment, news, technical)
      → credibility scorer → bounded bull/bear debate → trader → three-member risk
      committee (aggressive, conservative, neutral) → contradiction detector →
      portfolio manager.

    - Defined the claim schema so that an empty evidence reference list is rejected at
      generation time, making provenance a precondition of output rather than a
      post-processing check.

    - Bounded the debate and risk-committee rounds to fixed counts to cap cost and latency.

    - Implemented the portfolio-manager node to write a `decisions` row carrying both the
      rated action and the recorded dissent of the committee.

- **Key Challenges & Solutions:**
    - *Challenge:* Choosing between a supervisor-routed and a fixed topology.
    - *Solution:* Selected a fixed topology so that the execution trace of every run is
      identical and therefore auditable and comparable across runs — a supervisor that
      chooses its own path produces a record that cannot be compared run to run.

    - *Challenge:* The risk committee intermittently returned four claims where the tool
      schema expected three, failing validation.
    - *Solution:* Relaxed the tool contract to accept the committee's natural output shape
      rather than forcing a retry loop.

---

## Week 6: Durable Execution, Streaming and Human-in-the-Loop

- **Objective:** Make long agent runs survive process restarts and expose their progress
  live, with a mandatory human gate before any decision is finalised.

- **Tasks Planned & Executed:**

    - Compiled the graph with a PostgreSQL checkpointer (never SQLite) so in-flight runs
      are recoverable.

    - Set `interrupt_before=["portfolio_manager"]`, halting each run at a human-in-the-loop
      gate with the full debate and accumulated evidence-bound claims visible but
      conviction withheld.

    - Moved execution out of the HTTP request path into an Arq worker; the API returns a
      run identifier immediately.

    - Streamed worker events through Redis and exposed them over Server-Sent Events at
      `/api/v1/runs/{id}/stream`, consumed in the frontend by a `useRunStream` hook.

    - Implemented run retry, run cancellation, and Postgres-backed timeline replay of
      completed runs.

- **Key Challenges & Solutions:**
    - *Challenge:* Cancelled runs were abandoned in an ambiguous state rather than resolved.
    - *Solution:* Marked cancelled runs explicitly failed so the run table never carries a
      silently stranded row.

    - *Challenge:* Database transactions were being held open across LLM and vendor network
      calls, pinning connections for the length of a model round-trip.
    - *Solution:* Restructured the service layer so no transaction spans an external call.

---

## Week 7: Trust Layer — Source Credibility and Contradiction Detection

- **Objective:** Correct portfolio-manager conviction using the quality of the underlying
  sources and the disagreement among the agents, rather than reporting the model's own
  self-assessed confidence.

- **Tasks Planned & Executed:**

    - Formulated a credibility score over four dimensions — source authority, recency,
      corroboration, and bias-freedom — with authority priors assigned by source type
      (SEC filings highest, recognised major outlets 0.85, blogs and aggregators lower,
      social 0.30, market data 0.55).

    - Implemented the contradiction detector over cross-agent claims, with severity grading.

    - Derived a confidence band as mean credibility less a severity-weighted contradiction
      penalty, with thresholds at 0.70 for *high* and 0.45 for *medium*.

    - Surfaced the credibility score, contradiction list and confidence band in the
      frontend Trust/Provenance panel alongside the thesis.

- **Key Challenges & Solutions:**
    - *Challenge:* Defining conviction calibration in the absence of accumulated outcome
      history against which to fit it.
    - *Solution:* Derived the band analytically from the credibility formula and deferred
      empirical fitting — a decision whose consequences the Week 12 ablation later exposed
      and quantified.

---

## Week 8: Identity, Tenancy Enforcement and Audit Trail

- **Objective:** Consolidate authentication onto a single provider and prove tenant
  isolation empirically rather than by assertion.

- **Tasks Planned & Executed:**

    - Adopted Clerk organisations as the single identity provider, eliminating the Phase II
      three-way JWT/OAuth/API-key sprawl, with auto-provisioning of organisations on first
      authentication.

    - Implemented scoped, hashed API keys for programmatic access.

    - Added role-based access control guards at the router dependency layer.

    - Wrote cross-organisation isolation tests (`tests/test_rls.py`) exercising RLS
      directly, including a populated table of 23 API keys belonging to 23 distinct
      organisations.

    - Instrumented the append-only audit trail end to end and asserted it in tests.

- **Key Challenges & Solutions:**
    - *Challenge:* The RLS organisation-context SQL was set incorrectly, so policies did not
      engage as intended in production.
    - *Solution:* Corrected the session-context statement and centralised it in `get_db` and
      the worker middleware so it can be set in exactly one place.

    - *Challenge:* Two isolation test cases are vacuous when the test database role holds
      `BYPASSRLS`, because a superuser is exempt from the very policies under test.
    - *Solution:* Recorded this explicitly as a verification limitation in the report and
      carried it into Phase IV rather than allowing a passing test to imply a guarantee it
      did not establish.

---

## Week 9: Product Frontend — War Room, Trust Panel and Decision Journal

- **Objective:** Build the Next.js 15 / React 19 product surface through which an analyst
  runs, inspects and defends an analysis.

- **Tasks Planned & Executed:**

    - Built the War Room: live streaming of agent progress, exposed agent reasoning, both
      sides of the debate, and the human-in-the-loop approval gate.

    - Built the Trust/Provenance panel resolving each claim to its supporting evidence spans.

    - Built the Decision Journal, watchlists with alerts, and a previous-runs list.

    - Added PWA support (Serwist) for installability, and light/dark/system theming across
      the application.

    - Placed the "Not investment advice" disclaimer on every thesis view, shared report and
      PDF footer.

- **Key Challenges & Solutions:**
    - *Challenge:* Frontend data fetches fired before Clerk authentication resolved,
      producing spurious 403s; middleware behaved differently once deployed to Vercel.
    - *Solution:* Gated fetches on resolved auth state and corrected the middleware matcher
      for the deployed environment.

---

## Week 10: Decision–Outcome–Lesson Flywheel, Reports and Billing

- **Objective:** Close the loop from a recorded decision to a measured outcome to a lesson
  retrieved into subsequent runs, and make the thesis exportable as a defensible artifact.

- **Tasks Planned & Executed:**

    - Implemented scheduled outcome measurement scoring past decisions against realised,
      benchmark-aware returns.

    - Generated lessons from scored outcomes, embedded them with `gemini-embedding-001` at
      `output_dimensionality=1536`, and retrieved top-k lessons via pgvector into the
      portfolio manager's final prompt.

    - Built cited HTML and PDF thesis reports (`xhtml2pdf`) with expiring share links and
      compliance watermarking, stored in R2/S3 object storage rather than on local disk.

    - Integrated AgentMail for report delivery over the `intelliforge.tech` domain.

    - Integrated Stripe for seat and usage billing.

- **Key Challenges & Solutions:**
    - *Challenge:* The embedding model originally selected (`text-embedding-004`) was no
      longer served, silently breaking lesson retrieval.
    - *Solution:* Repointed embeddings at `gemini-embedding-001` and documented the model
      identity in the deploy runbook so the dependency is visible.

    - *Challenge:* Users registered through the identity provider could carry an unmailable
      `@users.clerk` address, stranding report delivery.
    - *Solution:* Detected and rejected such addresses at the point of delivery with a clear
      user-facing message.

---

## Week 11: Cost-Tier LLM Routing and Multi-Provider Resilience

- **Objective:** Route each graph node to an appropriate cost tier with provider fallback,
  and meter spend per run.

- **Tasks Planned & Executed:**

    - Defined three tiers — `fast` (analysts), `standard` (debate and trader), and
      `premium` (portfolio manager) — each backed by an ordered provider route.

    - Implemented fallback to the next route when an API key is absent *or* when a provider
      has retired the model.

    - Added a `MODEL_COSTS` table metering USD per run, and made truncated structured
      output survivable rather than fatal.

    - Implemented `QUORUM_LLM_STUB`, forcing deterministic, explicitly labelled output when
      no LLM keys are present, so a stub run can never be mistaken for a live one.

- **Key Challenges & Solutions:**
    - *Challenge:* Analysis runs began failing outright when a provider end-of-lifed a model
      in the `fast` route and returned HTTP 410; a stale model identifier in the routing
      table took the whole system down.
    - *Solution:* Removed every decommissioned route, repointed the tiers at models
      confirmed against each provider's live `GET /v1/models`, and recorded the standing
      rule that a route may never be added from memory.

    - *Challenge:* Newer Claude models reject a `temperature` parameter.
    - *Solution:* Made the gateway omit the parameter for those model families.

---

## Week 12: Evaluation Harness, Twenty-Ticker Experiment and Ablation Study

- **Objective:** Measure the system against its own claims, including an ablation isolating
  the contribution of the trust layer and the debate.

- **Tasks Planned & Executed:**

    - Built an automated eval harness runnable in CI over a golden dataset.

    - Executed the full experiment on twenty equities with live language models over the
      434-item evidence corpus, plus two ablation arms — `no_trust` and `no_debate`.

    - Measured provenance integrity: **100% of 865 claims carried at least one evidence
      reference**, at 1.86 references per claim (1.83–1.86 across arms), 43.2 claims per run.

    - Measured latency and cost: approximately **200 seconds median and \$0.0596 per
      analysis**; the debate accounts for roughly 40% of token spend and produces 59% more
      evidence-bound claims.

    - Diagnosed and reported a **negative result**: the full system returned `HOLD` on all
      twenty tickers, so predictive accuracy is not established.

- **Key Challenges & Solutions:**
    - *Challenge:* Conviction collapsed uniformly and the output degenerated to a single
      recommendation.
    - *Solution:* Used the ablation to localise the cause to two specific constants in the
      trust layer — (i) band thresholds unreachable on the credibility scale the scorer
      actually occupies (measured mean 0.602, maximum 0.652, against a 0.70 *high* floor
      that would require an aggregate of 0.94), and (ii) a bull-versus-bear contradiction
      emitted unconditionally with a severity floor of 0.7, penalising the mere presence of
      a debate. Removing the trust layer raised mean conviction from 0.285 to 0.513 and
      recovered three BUY recommendations.

    - *Challenge:* Establishing that the collapse was not an artifact of poor evidence.
    - *Solution:* Compared against an earlier identical experiment run on synthetic
      evidence; replacing it with real filings, prices and news changed neither the action
      distribution nor the conviction range, showing evidence quality was not the binding
      constraint.

---

## Week 13: End-to-End Verification, Observability and Architectural Hardening

- **Objective:** Verify the deployed system behaves as specified, and close the defects that
  verification exposed.

- **Tasks Planned & Executed:**

    - Ran the Playwright E2E suite across marketing, settings, War Room and Journal
      journeys, locally and against live production on 2026-09-09.

    - Fixed four defects present in shipped code that the 279-case backend suite had not
      surfaced — including `GET /api/v1/auth/me` returning HTTP 500 for a class of valid
      stored users whose addresses fell under RFC 6761 special-use top-level domains.

    - Recorded the wider suite result honestly: **273 of 279 backend tests pass**, with the
      residual failures attributable to the two vacuous RLS cases under a `BYPASSRLS` role
      and to the social providers returning HTTP 403.

    - Closed point-in-time leaks in the ingestion path and hardened the LLM layer.

    - Enforced the `api → services → repositories` layering in code, removing remaining
      violations.

    - Migrated LLM tracing from LangSmith to Langfuse and surfaced each run's verdict as its
      trace output.

    - Fixed CI: quoted the Postgres health check and cleared all lint errors.

- **Key Challenges & Solutions:**
    - *Challenge:* Several E2E run-detail assertions failed not on product behaviour but on a
      26-second cold analysis start against a 15-second assertion timeout.
    - *Solution:* Distinguished timing failures from functional ones in the reported results
      rather than reporting a single undifferentiated pass rate.

---

## Week 14: Technical Report, Defence Deck, Documentation and Final Submission

- **Objective:** Produce the Phase III written and oral deliverables, with every figure and
  table traceable to a measured artifact.

- **Tasks Planned & Executed:**

    - Wrote the IEEE-formatted Phase III technical report covering the re-architecture,
      methods, results, ablation, limitations and Phase IV work.

    - Generated all result tables and figures directly from the stored evidence artifacts,
      guarded so that a table can never silently describe a different experiment than the
      one it is captioned with, and so that a missing figure asset fails visibly.

    - Verified every cited reference against the published record.

    - Pinned each end-to-end figure to the date it was actually measured.

    - Prepared the Phase III defence slide deck and the live demo runbook, with a
      pre-flight script asserting live (not stub) mode before any demonstration.

    - Completed the documentation layer — architecture map, deploy runbook, documentation
      hub and an explorable architecture diagram — and obtained industry mentor sign-off.

- **Key Challenges & Solutions:**
    - *Challenge:* Reporting a negative calibration result without either overstating the
      system's capability or understating what it did establish.
    - *Solution:* Separated the guarantee that held unconditionally (provenance, 100% of 865
      claims) from the one that did not (conviction calibration), stated the latter as a
      diagnosed and localised defect with the two responsible constants named, and made its
      recalibration the first task of Phase IV.

---

## Summary of Semester Deliverables & Verification

| Evaluation Component | Weightage | Target Deliverable | Completion Status |
| --- | --- | --- | --- |
| **Model Implementation & Simulation** | 30% | Thirteen-agent LangGraph pipeline, provenance-first Postgres/RLS schema, trust layer, durable checkpointed execution, Next.js War Room, deployed on Vercel/Fly/Neon | Complete (100%) |
| **Results & Performance Analysis** | 25% | Twenty-ticker live evaluation over 434 evidence items, two-arm ablation, provenance/latency/cost tables, tenant-isolation and E2E verification | Complete (100%) |
| **Technical Report / Paper** | 25% | IEEE-formatted comprehensive research report with verified references and artifact-generated figures | Complete (100%) |
| **Final Viva Presentation** | 10% | Structured Phase III evaluation slide deck with live demo runbook | Complete (100%) |
| **Weekly Technical Diary** | 10% | Signed 14-week dated implementation logbook | Complete (100%) |

**Date:** September 11, 2026

**Student Signature:** ____________________     **Guide Signature:** ____________________
