#!/usr/bin/env bash
# Pre-demo warm-up (QA D8). Wakes the Fly API machine and the Neon compute, then
# touches every endpoint the demo pages load so the first click is not the slow one.
#
# GET requests only. It never creates, approves or resumes a run, so it costs no LLM
# credits and changes no data. Prints each URL's status and time.
#
#   API_URL=https://new-code-fin-api.fly.dev \
#   FRONTEND_URL=https://quorum.intelliforge.tech \
#   QUORUM_TOKEN=<Clerk session JWT or API key> \
#   DEMO_RUN_ID=ed3483aa-44fa-49db-b419-a1d0e3727775 \
#   scripts/warmup.sh
#
# Optional: HITL_RUN_ID (a run held for review; GETs its /interrupt),
#           WARMUP_PASSES (default 2), WARMUP_TIMEOUT (seconds per request, default 40).
# Without QUORUM_TOKEN only the public endpoints and pages are warmed.
# Run it 5-10 minutes before the demo; Neon suspends again after its idle timeout.
set -euo pipefail

API_URL="${API_URL:?set API_URL, e.g. https://new-code-fin-api.fly.dev}"
API_URL="${API_URL%/}"
FRONTEND_URL="${FRONTEND_URL:-}"
FRONTEND_URL="${FRONTEND_URL%/}"
TOKEN="${QUORUM_TOKEN:-}"
PASSES="${WARMUP_PASSES:-2}"
TIMEOUT="${WARMUP_TIMEOUT:-40}"
failures=0

get() { # get <label> <url> [auth]
  local label="$1" url="$2" auth="${3:-}" out
  local -a args=(-sS -o /dev/null -w '%{http_code} %{time_total}' --max-time "$TIMEOUT")
  [[ -n "$auth" && -n "$TOKEN" ]] && args+=(-H "Authorization: Bearer $TOKEN")
  if out=$(curl "${args[@]}" "$url" 2>/dev/null); then
    read -r code secs <<<"$out"
  else
    code="ERR" secs="$TIMEOUT"
  fi
  printf '  %-4s %7.2fs  %s\n' "$code" "$secs" "$label"
  [[ "$code" =~ ^(2|3)[0-9][0-9]$ ]] || failures=$((failures + 1))
}

echo "1) Wake the API machine (liveness, no DB)"
get "health/live" "$API_URL/api/v1/health/live"

echo "2) Wake Neon (deep health touches the DB; retried while it resumes)"
db_ok=0
for attempt in 1 2 3 4 5; do
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time "$TIMEOUT" \
    "$API_URL/api/v1/health" 2>/dev/null || true)
  echo "  attempt $attempt: ${code:-ERR}"
  if [[ "$code" == "200" ]]; then db_ok=1; break; fi
  sleep 3
done
((db_ok)) || failures=$((failures + 1))

api_paths=(
  "auth/me|/api/v1/auth/me"
  "runs list|/api/v1/analysis/runs?limit=20&include_failed=false"
  "alerts|/api/v1/watchlists/alerts"
  "watchlists|/api/v1/watchlists"
  "journal decisions|/api/v1/journal/decisions"
  "journal calibration|/api/v1/journal/calibration"
  "billing usage|/api/v1/billing/usage"
  "audit log|/api/v1/admin/audit-log?limit=25"
)
if [[ -n "${DEMO_RUN_ID:-}" ]]; then
  api_paths+=(
    "demo run|/api/v1/analysis/runs/$DEMO_RUN_ID"
    "demo claims|/api/v1/analysis/runs/$DEMO_RUN_ID/claims"
    "demo timeline|/api/v1/analysis/runs/$DEMO_RUN_ID/timeline"
  )
fi
if [[ -n "${HITL_RUN_ID:-}" ]]; then
  # GET only: reads the pending review. Nothing here approves or resumes it.
  api_paths+=("hitl interrupt|/api/v1/analysis/runs/$HITL_RUN_ID/interrupt")
fi

page_paths=("/" "/war-room" "/journal" "/watchlists" "/settings")
[[ -n "${DEMO_RUN_ID:-}" ]] && page_paths+=("/war-room/$DEMO_RUN_ID")

for pass in $(seq 1 "$PASSES"); do
  echo "3.$pass) API endpoints, pass $pass"
  if [[ -z "$TOKEN" ]]; then
    echo "  (QUORUM_TOKEN not set: skipping authenticated endpoints)"
  else
    for entry in "${api_paths[@]}"; do
      get "${entry%%|*}" "$API_URL${entry#*|}" auth
    done
  fi
  if [[ -n "$FRONTEND_URL" ]]; then
    echo "4.$pass) Frontend pages, pass $pass"
    for path in "${page_paths[@]}"; do
      get "page $path" "$FRONTEND_URL$path"
    done
  fi
done

if ((failures > 0)); then
  echo "Done with $failures non-2xx/3xx responses (see above)."
  exit 1
fi
echo "Done. Everything answered."
