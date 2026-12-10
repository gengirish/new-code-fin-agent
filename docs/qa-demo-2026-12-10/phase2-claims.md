# Phase 2: claims integrity (D2, D3, D4)

Branch `fix/qa-demo-2026-12-10`. No migrations, no prod reads or writes, no prompt changes.

## D2 root cause: (b) refs produced but dropped in persistence

The 09/12 runs show most claims with 0 evidence refs and never more than 1.
The code before `62e3f4a` produces exactly that pattern with a live model:

1. Prompts listed evidence content but **no ids** (`evidence_snippet` at `62e3f4a^`),
   so a live model invented ids such as `ev-1` or `10-K p.3`.
2. `_normalize_drafts` (analysts) only filled in an **empty** id list; invented
   ids passed through. Debate and risk nodes had no fallback at all.
3. `AnalysisPersistence._persist_claim` ran every id through `parse_uuid` and
   **silently discarded** non-UUIDs, so those claims got no `claim_evidence` rows: 0 refs.
4. The few claims with exactly 1 ref are analyst claims where the model returned
   an empty list and got `fallback[:1]`. That's why the maximum is 1.

It is not (a): the agents do emit ids. It is not (c): `/claims` joins
`claim_evidence` correctly and the UI counts `evidence_ids` from it.

`62e3f4a` (prompts now tag every item `[id=…]`, plus `sanitize_claim_evidence`)
fixed it in the agent layer, but it only reached `main` on 04/11 (PR #1). A
09/12 run still showing the pattern means **prod is most likely running a
build from before 04/11**. To confirm, run `fly releases -a quorum-worker`
(needs `fly auth login`).

Evidence in tests:
- `tests/test_claims_integrity.py::test_invented_ids_still_leave_every_claim_cited_and_unique`
  runs the whole stub graph with every claim citing invented ids. On this branch
  every claim keeps >= 1 real ref.
- `tests/test_claim_persistence_unit.py::test_non_uuid_refs_are_logged_not_silently_dropped`
  reproduces step 3 (invented ids, 0 links) and checks it is now logged.

Changes:
- Persistence logs every dropped id (`claim persisted with dropped evidence refs`),
  and duplicate ids link only once.
- The trust panel shows "Claims with evidence: N/M" in place of "Every claim cites evidence".

Prod needs **no code change beyond deploying `main` plus this branch**. Old runs
keep 0 refs, because the cited ids were never stored and can't be recovered.

## D3: duplicate claims

The duplication is server-side, not in the client. Bull, bear and risk nodes
return claims both top-level and inside their `DebateRound`, and persistence
wrote both. Against the old persistence code, the end-to-end test stores 18
rows for 9 unique claims.

- Each claim is written once, keyed on (agent, stance, normalised text). A key
  already stored for the run is skipped, so a replayed node update is a no-op.
- `ClaimRepository.list_by_run` collapses duplicate rows from older runs, which
  fixes `/claims`, PDF reports and alerts with no backfill.
- The HITL review header counts the same unique set.
- The client dedupes by id and key (`frontend/lib/claims.ts`).

Not done (needs approval): a migration adding a round column and a unique index
`(analysis_run_id, agent, round, md5(text))`. It would first need existing
duplicates deleted in prod, so I'd leave it until after the demo.

## D4: thesis truncation

- `_default_thesis_from_state` keeps the full bull and bear text. The executive
  summary shortens on a word boundary with "…" (`quorum/domain/thesis_text.py`).
- The decision detail returns `bull_case` / `bear_case` in full, read from the
  run's stored debate steps. **Existing decisions** (e.g. TATASTEEL) therefore
  render in full with no backfill. The UI shows "Bull case" and "Bear case" as
  separate paragraphs.
- Lesson text shortens on a word boundary. **Existing lesson rows keep their old
  "…the co." text**, because rewriting them would be a prod write.

## Scripts and tests added (keep)

- Backend: `tests/test_claim_persistence_unit.py`, `tests/test_claims_integrity.py`,
  `tests/test_thesis_text_unit.py`, `tests/test_journal_debate_cases.py`.
  D3 and D4 repros in `tests/test_qa_demo_repro.py` now pass.
- Frontend: `frontend/tests/unit/claims.test.ts`, `frontend/tests/unit/thesis.test.ts`,
  `frontend/e2e/specs/journal-thesis.spec.ts` (fixture extended).
