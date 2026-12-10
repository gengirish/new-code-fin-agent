# Quorum as an MCP server

Quorum exposes your firm's research to MCP clients (Claude Code, Claude Desktop, other MCP
hosts) over **Streamable HTTP at `/mcp`**, authenticated with an org API key. Every
response carries the line **"Not investment advice."** and the run `mode`
(`live`, `stub` or `degraded`); stub output is labelled as such.

**What is deliberately not here:** approving, resuming or editing a PM decision. Human
review stays in the Quorum app, so the audit trail always names the person who approved
each decision.

## 1. Create an API key

An admin or manager creates a key (the secret is shown once):

```bash
curl -X POST https://<api-host>/api/v1/keys \
  -H "Authorization: Bearer <clerk-token>" -H "Content-Type: application/json" \
  -d '{"name": "claude-desktop", "scopes": ["runs:read", "runs:write", "journal:read", "evidence:read"]}'
```

Keys look like `quorum_...`. Revoke with `DELETE /api/v1/keys/{id}`; a revoked key stops
working immediately.

## 2. Configure your client

Claude Code:

```bash
claude mcp add --transport http quorum https://<api-host>/mcp \
  --header "Authorization: Bearer quorum_xxx"
```

Claude Desktop (`claude_desktop_config.json`, via the `mcp-remote` bridge):

```json
{
  "mcpServers": {
    "quorum": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote", "https://<api-host>/mcp",
        "--header", "Authorization: Bearer ${QUORUM_API_KEY}"
      ],
      "env": { "QUORUM_API_KEY": "quorum_xxx" }
    }
  }
}
```

Production API host: the Fly app `new-code-fin-api`. Locally: `http://localhost:8000/mcp`.

## 3. Tools

| Tool | Scope | Returns |
|------|-------|---------|
| `start_analysis(ticker, as_of?)` | `runs:write` | `run_id` immediately; the run is queued on the Arq worker and never holds the connection |
| `get_run_status(run_id)` | `runs:read` | status, stages completed, current stage, mode |
| `get_thesis(run_id)` | `runs:read` | rating, conviction, bull/bear/risk summaries, dissent, claims with evidence spans and source URLs |
| `search_journal(ticker?, since?, rating?)` | `journal:read` | past decisions (newest 20) with outcomes |
| `get_decision(decision_id)` | `journal:read` | decision, outcomes per horizon, lesson |
| `get_calibration()` | `journal:read` | the org's hit rate and calibration |
| `get_evidence(evidence_id)` | `evidence:read` | full span and source metadata; licensed content is withheld |

Runs started here show up in the War Room like any other run. Typical flow:
`start_analysis` -> poll `get_run_status` -> `get_thesis`.

## 4. Scopes

`runs:read`, `runs:write`, `journal:read`, `evidence:read`. The legacy scope `read` means
all three read scopes (not `runs:write`). Scopes limit **API keys only**; Clerk users are
governed by their role. The same scopes protect the REST endpoints a key may reach:
`/api/v1/analysis/runs*` (create, list, get, claims, timeline, stream) and
`/api/v1/journal/*` (decisions, calibration). Everything else (billing, members, key
management, HITL interrupt/resume/retry) rejects API keys with 403.

## 5. Audit and metering

- Each tool call writes an append-only `audit_logs` row (`mcp_tool_called`) with the key
  id, tool, ticker and whether the call was allowed. Denied calls are logged too.
- Each authenticated HTTP request records `api_keys.last_used_at` (at most once a minute)
  and one `api_call` usage row; runs started through MCP count as runs when they complete.

## 6. Implementation notes

- `quorum/mcp_server/`: ASGI auth wrapper, tool definitions, app builder. Tools call
  `quorum/services/mcp_tool_service.py` only.
- The server is stateless with JSON responses (no session affinity needed on Fly).
- Built on the official `mcp` SDK 2.x (`MCPServer`, not the 1.x `FastMCP`).
- Phase 2 (not built): OAuth, so Quorum can be listed as a one-click connector.
