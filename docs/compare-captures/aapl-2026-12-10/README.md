# AAPL capture, 2026-12-10

Raw output behind `frontend/content/compare-chatgpt.ts`. Nothing here is edited.

| File | What it is |
| --- | --- |
| `quorum-research-record.json` | Hashed research record of Quorum run `5952d2ec-5843-4534-b861-920336cd5b0e` (live mode, SHA-256 `7814407a82e5922653fd46f163e60657dc679a460f0256e58d7a8b3e23294bfe`). Check it with `quorum.domain.research_record.verify_envelope`. |
| `quorum-research-record.pdf` | The same record as PDF. |
| `quorum-hitl-draft.json` | The PM draft at the review checkpoint: Hold, confidence 0.65. |
| `quorum-journal-decision.json` | The decision journal entry after approval. |
| `openai-api-response.json` | The full OpenAI Chat Completions response (`gpt-5.5-2026-04-23`), with the prompt and capture time added under `_prompt` and `_captured_at`. |

How it was run:

- Quorum ran locally on 2026-12-10 against fresh Postgres and Redis containers, live mode, with the
  HITL dissent fix from PR #6. Every agent ran on `anthropic/claude-haiku-4-5`: the NIM
  `openai/gpt-oss-20b` route returned 410 Gone and fell back. The run cost $0.058905.
- The draft was approved unchanged by Claude Code (an AI agent), not by a human investment
  committee. The reviewer note in the record says so.
- The OpenAI side is one API call: one user message with the §3 prompt, no system prompt, default
  settings. It is not the ChatGPT app, so the page labels it "OpenAI API".
- Claim spans were checked word for word against the stored evidence and, for CNBC and Yahoo
  Finance, against the live article. Bloomberg serves a bot check to scripts, so its span still
  needs a human to check it against the article.
