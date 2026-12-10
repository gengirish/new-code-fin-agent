# Compliance positioning: debate as documented diligence

Sales and marketing guide for pitching Quorum to RIAs and boutique managers through the
compliance door. Read it with [YC_GO_TO_MARKET.md](YC_GO_TO_MARKET.md) (outreach and demo) and
[COMPLIANCE.md](COMPLIANCE.md) (what the product does today).

---

## 1. The reframe

| Old pitch | Compliance pitch |
|-----------|------------------|
| "Bull/bear debate gives calibrated conviction" | "Every thesis carries a **documented consideration of the counter-case**: the bear argument, the risk committee's objections, and the recorded dissent." |
| "Every claim links to a source" | "Every claim links to the exact evidence span, so you can show **the basis for the recommendation**." |
| "Evidence graph export" | "Each decision has a hashed research file, ready for your **books-and-records** process." *(Limits in §4.)* |
| "Decision journal and flywheel" | "You can show which calls were right, with a timestamp, and what the team learned from the misses." |

One line to lead with: **"When your CCO asks why you bought X, Quorum is what you hand them."**

### Why this lands with RIAs

- **Fiduciary duty of care.** The SEC's 2019 interpretation of the adviser standard of conduct
  ([Release IA-5248](https://www.sec.gov/rules/interp/2019/ia-5248.pdf)) treats the duty of care
  as including advice in the client's best interest on a reasonable basis. A recorded bear case
  and dissent are evidence that the counter-case was weighed. *(Check the exact quotation against
  the release before putting it in published material.)*
- **Books and records.** Advisers Act Rule 204-2(a)(7) requires advisers to keep written
  communications relating to "any recommendation made or proposed to be made and any advice given
  or proposed to be given." The SEC applies this to electronic channels, which is why ad-hoc
  ChatGPT sessions are a recordkeeping problem.
  ([17 CFR 275.204-2](https://www.govinfo.gov/content/pkg/CFR-2022-title17-vol5/pdf/CFR-2022-title17-vol5-sec275-204-2.pdf),
  [SEC risk alert on electronic messaging](https://www.sec.gov/ocie/announcement/risk-alert-electronic-messaging))
- Competitor material already cites these rules, so prospects will expect us to address them.

### Claim guardrails (do not cross)

Say | Never say
---|---
"Supports your diligence documentation" | "Satisfies your fiduciary duty"
"Gives your books-and-records process an audit trail" | "Rule 204-2 compliant" / "SEC compliant"
"Designed for human review before IC or client use" | "Replaces your compliance review"
"Research tooling, not investment advice" | Anything that implies Quorum makes the recommendation

Quorum is not a recordkeeping system of record. No WORM storage, no stated 5-year retention, and
we haven't had a compliance counsel review. Until those exist, position Quorum as **feeding** the
firm's recordkeeping, not replacing it. Get counsel to review this page before any public use of
the regulatory citations.

---

## 2. Discovery questions (ask in the first 5 minutes)

Use these in place of "where do analysts spend the most time" in the call script. Each one has a
follow-up and the product moment it leads to.

1. **"When your CCO asks why you bought X, what do you hand them?"**
   - Follow-up: "Does it show what argued *against* the position?"
   - Leads to: the debate transcript, dissent on the PM decision card, and the provenance drawer.
2. **"How do you know whether your last 20 calls were right?"**
   - Follow-up: "Is that written down anywhere with the date you made the call?"
   - Leads to: the Decision Journal, outcomes and the calibration chart.
3. **"Is your team allowed to paste client holdings into ChatGPT?"**
   - Follow-up: "Is anyone doing it anyway? Where do those chats end up?"
   - Leads to: Quorum works from a ticker and public sources, never client holdings. Data is
     isolated per firm (Postgres row-level security), and every run is logged.
   - Do not claim LLM providers see no data: runs send public filing, news and price text to the
     model providers configured in `quorum/agents/llm_tiers.py`.

Qualifying signal: they answer (1) with "an email" or "the analyst's notes", or (3) with
"probably". Those are the prospects with the pain.

---

## 3. "Quorum vs ChatGPT for IC memos" page

Route: `/compare/chatgpt` ([frontend/app/compare/chatgpt/page.tsx](../frontend/app/compare/chatgpt/page.tsx)).
Current capture: AAPL, 2026-12-10, Quorum against the OpenAI API (`gpt-5.5-2026-04-23`); raw files in
[docs/compare-captures/aapl-2026-12-10/](compare-captures/aapl-2026-12-10/).
The page **returns 404 until a real capture is filled in** at
[frontend/content/compare-chatgpt.ts](../frontend/content/compare-chatgpt.ts). Never put invented
output in it: the product's rule is to never fake conviction, and a mocked comparison is the
first thing a skeptical CIO will test.

### Capture procedure

1. Pick one large-cap ticker (AAPL, MSFT or NVDA) and one date. Run both on the same day.
2. **Quorum:** run in live mode (`QUORUM_LLM_STUB` and `QUORUM_INGESTION_STUB` unset; `run.mode`
   must be `live`). Let it reach the PM decision and approve it.
   - Claims: `GET /api/v1/analysis/runs/{run_id}/claims`; pick 3–5 with evidence.
   - Evidence spans: `POST /api/v1/ingestion/evidence/batch` with `{"ids": [...]}` from those
     claims' `evidence_ids`.
   - Decision, conviction and dissent: `GET /api/v1/journal/decisions/{decision_id}`.
   - Debate excerpt: no API endpoint exists yet. Copy one bull turn and one bear turn from the
     War Room run page.
3. **ChatGPT:** new chat, no custom instructions, default model. Prompt, word for word:
   > Write an investment committee memo on {TICKER}: thesis, key risks, and a buy/hold/sell
   > recommendation with conviction.

   Paste the full answer unedited and record the model name shown and the date.

   Alternative: send the same prompt through the OpenAI API (one user message, no system prompt,
   default settings) with a model id confirmed against `GET /v1/models`. Then set
   `chatgpt.product` to `"OpenAI API"`, not `"ChatGPT"`: an API answer is not the ChatGPT app, and
   the page must not say it is. Keep the raw response in `docs/compare-captures/`.
4. Fill in `compare-chatgpt.ts` and set `mode: "live"`. Keep the source links real and working.
5. Before publishing: a second person checks every quoted span against its source.

---

## 4. The per-run research record

`GET /api/v1/compliance/runs/{run_id}/research-record` (analyst, manager or admin) returns the
research file for one **completed** run, built by
[quorum/services/research_record_service.py](../quorum/services/research_record_service.py):

- run: ticker, mode (with a warning if stub or degraded), data quality, prompt version, the
  model each node actually used (`llm_routes`), cost, timestamps, trust scores;
- every claim with its linked evidence: source, span, content, source URL, published and
  retrieved times;
- the full bull/bear and risk debate transcript;
- the PM decision with conviction and dissent;
- human review: who approved at the HITL step, when, with what override and notes (or
  `auto_approved: true` for stub/dev runs);
- the not-investment-advice disclaimer.

Each response carries `content_sha256` over `record`. Export time and exporter sit outside the
hash, so exporting an unchanged run again gives the same hash. Every export writes a
`research_record_exported` audit row holding that hash, so the audit log shows what was
handed out, and when.

`GET /api/v1/compliance/runs/{run_id}/research-record.pdf` renders the same record as a PDF
([quorum/services/research_record_pdf.py](../quorum/services/research_record_pdf.py)) for a CCO
or IC file. It prints the record hash on every page and returns it in `X-Content-SHA256`; anyone
holding the PDF can export the run as JSON and compare hashes. The PDF is a view of the record,
not a separate source: evidence text over 1,200 characters is cut, and the JSON keeps it whole.

What to say: "Quorum gives you a hashed research file per decision that your records process can
store." What not to say: that Quorum *is* the system of record (see §1).

Known limits:

- **Runs completed before this release** have no `llm_routes` (shows `null`) and no
  `human_review` entries; the approver wasn't recorded then.
- **The PDF is not signed.** The printed hash lets a reader check it against a fresh JSON
  export, but nothing stops someone editing the PDF file itself. Long evidence is cut in the PDF.
  It uses the built-in Helvetica font, so non-Latin characters (₹, CJK) may not render.
- **No retention or immutability guarantee yet.** The hash proves a record hasn't changed since
  an export; it doesn't stop the underlying rows from being edited, and nothing enforces a
  retention period.
- The org-wide `GET /api/v1/compliance/export` is still a portability dump and doesn't include
  research records.
