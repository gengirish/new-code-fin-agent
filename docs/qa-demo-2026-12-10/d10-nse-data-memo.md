# D10: NSE data plausibility. Findings and fix scope

**Status:** memo only; nothing is implemented. Code references are to `origin/main` at `a966c38`. Where this branch already differs (the benchmark row), the memo says so. Nothing was fetched from production. The root cause was reproduced offline from the code.

## Root cause: the TATASTEEL debate ran on made-up numbers

The figures QA saw, "$441.00" close and "$491 billion" market cap, are exactly the Yahoo adapter's synthetic stub for the bare symbol `TATASTEEL`. They are not market data:

| Symbol | Stub price | Stub market cap | Stub P/E |
|---|---:|---:|---:|
| `TATASTEEL` | **441.00** | **491 B** | 23.0 |
| `TATASTEEL.NS` | 287.00 | 787 B | 15.0 |

The stub values are derived from `sha256(symbol)` in `ingestion/yahoo.py:287-296` (price 50–500, market cap 100–999 B, always labelled "USD"). Here is how a live run ended up using them:

1. **The ticker is passed to Yahoo unchanged.** `normalize_symbol` (`ingestion/base.py:192`) maps metals, crypto and forex, but has no NSE or BSE rule. Yahoo has no bare `TATASTEEL`; the live symbol is `TATASTEEL.NS` (NSE) or `TATASTEEL.BO` (BSE).
2. **Yahoo returns no data, and the quote adapter invents some.**
   - Yahoo answers with empty data, which raises `NoMarketDataError`. That error is a `SourceError` (`base.py:56`).
   - `YahooSource.fetch` catches every `SourceError` and returns `_stub_result` (`yahoo.py:81-84`).
   - The technical path handles the same error correctly: it declines, and returns `empty_technical(no_market_data=True)` (`adapter.py:124-139`). So the two paths in the same adapter disagree.
3. **The stub text says "USD", and the market cap carries no currency at all** (`market cap 491,000,000,000`). The agents then wrote "$".
4. **The run is marked `degraded`** (`domain/data_quality.py:79`). The War Room banner shows that, but the fabricated numbers still went into the debate as evidence.

## Market-data provider and ticker mapping

**Provider:** Yahoo Finance's unofficial endpoints, the v7 quote API with a v8 chart fallback (`ingestion/yahoo.py`), plus `fetch_yfinance_technical` for indicators. No other quote vendor is wired up.

**Mapping today:** none for India. A user has to type `TATASTEEL.NS`. The D16 ticker validation (`^[A-Z0-9.\-&]{1,20}$`) accepts that, and `M&M.NS` too.

**Mapping proposed:**
- `.NS` and `.BO` pass through unchanged; they are already Yahoo's form.
- **Do not silently map bare symbols to `.NS`.** Some bare symbols are ambiguous: `INFY`, `WIT` and `HDB` are US-listed ADRs.
- When a bare symbol returns no data, fail the ingest with "No market data for TATASTEEL. Did you mean TATASTEEL.NS (NSE) or TATASTEEL.BO (BSE)?". The suggestion comes from one Yahoo search probe.
- *Product decision:* whether to offer an exchange picker in the form instead.

## Every synthetic data path

These paths fabricate content in **live** mode, not only when `QUORUM_INGESTION_STUB` is set:

| # | Path | Trigger in live mode | What it fabricates | Proposal |
|---|---|---|---|---|
| 1 | `yahoo.py:84` → `_stub_result` (`:287`) | any HTTP error, throttle, or **no market data** | price, P/E, market cap, OHLCV, labelled USD | Decline like the technical path does: no items, `no_market_data` |
| 2 | `social.py:225` | `no_social_posts` (likely for most NSE names) | "Synthetic Reddit post mentioning {ticker}" (the "synthetic social sentiment" QA saw) | Return empty; the sentiment analyst declines |
| 3 | `social.py:232-234` | any fetch error | as row 2 | Return empty with the error reason |
| 4 | `news.py:99`, `:111` | `no_headlines` | three generic headlines ("beats revenue expectations…") | Return empty |
| 5 | `news.py:119` | network error | as row 4 | Return empty and mark retryable |
| 6 | `sec.py:95`, `:104` | no filings in window, or network error | stub filing text | Return empty. **Every** Indian ticker has no SEC CIK (this already raises `NoMarketDataError`, which the orchestrator records, `orchestrator.py:197`). |
| 7 | `adapter.py:200`, `payloads.py:73` | always | `sentiment_scores: {placeholder: true}`, "Headline tone is a placeholder summary" | Keep it labelled, or drop the field |
| 8 | `ohlcv.py:136` `stub_technical` | stub flag only | indicators | OK, labelled stub mode |
| 9 | `exa.py:314` | stub flag only | nothing (empty result) | OK |
| 10 | `mock_vendor.py` | demo connection only | "[MOCK VENDOR – synthetic demo data]" | OK, labelled |

The principle I'd propose: in live mode a source either returns real data or declines with a reason. Synthetic content only exists when stub mode is switched on deliberately (`run.mode = "stub"`). That matches CLAUDE.md's "never fake conviction".

## Currency (INR) through to the UI

Today Yahoo's live quote already returns `currency` (INR for `.NS` and `.BO`) and `fullExchangeName`. The adapter stores them in evidence metadata, but defaults to `"USD"` (`yahoo.py:155`) when they are missing. Nothing after that carries them.

| Layer | Change |
|---|---|
| Ingestion | Drop the `"USD"` default (unknown means `null`), and put the currency into the market-cap text (`market cap ₹… INR`). |
| Data | `tickers.exchange` already exists. Add `tickers.currency` and `analysis_runs.currency`/`exchange`, set from the quote. This is an additive Alembic migration, re-chained after `017`. |
| Agents | Analyst prompts: "quote prices in the evidence currency; never assume USD". Add a check that flags `$` in claims when the run currency is not USD. |
| API | `currency` and `exchange` on `RunResponse` and the journal decision payloads (Pydantic). |
| UI | An "NSE · INR" chip on the run header and decision detail (Zod schema). Number formatting uses `Intl.NumberFormat('en-IN', {currency})`, which gives lakh/crore grouping, wherever the UI renders amounts. |
| Outcomes | **Already fixed on this branch** (Phase 1, `66d57d2`): `.NS` → `^NSEI` (Nifty 50) and `.BO` → `^BSESN` (Sensex) in `domain/benchmarks.py`, and `ingestion_service` stores the matching benchmark series, so an Indian ticker's excess return is no longer measured against SPY. `origin/main` does not have this yet. What's left: delete the now-unused `BENCHMARK_SYMBOL = "SPY"` in `memory_service.py`. |

## Scope and effort

| Item | Effort |
|---|---:|
| 1. In live mode, decline instead of fabricating (rows 1–6), with tests per source and the analysts handling empty sources | 2 d |
| 2. NSE/BSE handling: pass-through, "did you mean .NS / .BO" error, tests | 1 d |
| 3. Currency and exchange end to end (migration, API, Zod, chip, `Intl` formatting) | 2 d |
| 4. ~~`.NS`/`.BO` benchmarks~~ done in `66d57d2`; delete the unused `SPY` constant | 0 d |
| 5. Prompt rule and the `$` claim check | 0.5 d |
| 6. Live verification against Yahoo for `TATASTEEL.NS`, `RELIANCE.NS` and `M&M.NS` on a local stack (costs LLM credits, so needs your OK) | 0.5 d |
| **Total** | **about 6 days** |

**Smallest useful slice (1.5 days):** items 1 and 2 only. They stop invented numbers reaching a debate, and tell the user to type `.NS`.

**For the demo:** avoid Indian tickers. If you must show one, type `TATASTEEL.NS`. The live quote should then come back in INR, but social and news may still be synthetic (rows 2–5), and the run will show as `degraded`.

## Questions for you

1. Decline vs. fabricate (row 1–6 proposal): OK to remove the live-mode fallbacks? It changes what users see for thin-coverage tickers: fewer claims, and more "no data" in place of fake data.
2. Bare-symbol handling: error with a suggestion (recommended), an exchange picker, or auto-try `.NS`?
3. ~~Nifty 50 or Sensex for `.BO`?~~ Already settled in Phase 1 (`66d57d2`): Sensex for `.BO`, Nifty 50 for `.NS`. Say if you want Nifty 50 for both.
