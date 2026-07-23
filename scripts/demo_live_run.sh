#!/usr/bin/env bash
# Drive the full authenticated demo journey against production and report the result.
# Clerk session tokens expire ~60s after minting, so grab a FRESH one right before running:
#   1. Open https://quorum.intelliforge.tech/war-room (signed in), DevTools > Network
#   2. Trigger any request to new-code-fin-api.fly.dev, copy the Authorization Bearer value
#   3. QUORUM_TOKEN='eyJ...' bash scripts/demo_live_run.sh [TICKER]
set -uo pipefail

API="${QUORUM_API_URL:-https://new-code-fin-api.fly.dev}"
WEB="${QUORUM_WEB_URL:-https://quorum.intelliforge.tech}"
TICKER="${1:-AAPL}"
TOKEN="${QUORUM_TOKEN:-}"

if [[ -z "$TOKEN" ]]; then
  echo "ERROR: set QUORUM_TOKEN to a fresh Clerk bearer token (see header of this script)."
  exit 2
fi

auth=(-H "Authorization: Bearer $TOKEN")
jqp() { python3 -c "import sys,json; d=json.load(sys.stdin); print($1)" 2>/dev/null; }

echo "== Live demo journey: $TICKER =="
echo "API $API"

# Fail fast on an expired/invalid token before creating anything.
me=$(curl -s -m 20 "${auth[@]}" "$API/api/v1/analysis/runs?limit=1" -w "\n%{http_code}")
code=$(tail -n1 <<<"$me")
if [[ "$code" != "200" ]]; then
  echo "AUTH FAILED (HTTP $code): $(head -n1 <<<"$me")"
  echo "Token is likely expired — Clerk tokens live ~60s. Grab a fresh one and rerun."
  exit 1
fi
echo "auth OK"

echo "[1] create run"
resp=$(curl -s -m 30 "${auth[@]}" -H 'Content-Type: application/json' \
  -X POST "$API/api/v1/analysis/runs" --data-raw "{\"ticker\":\"$TICKER\"}")
run_id=$(echo "$resp" | jqp "d['run_id']")
if [[ -z "$run_id" ]]; then echo "FAIL: no run_id in response: $resp"; exit 1; fi
echo "  run_id=$run_id"
echo "  URL: $WEB/war-room/$run_id"

poll() { # waits until status matches one of the args; echoes final status
  local want="$1"
  for _ in $(seq 1 90); do
    local r st
    r=$(curl -s -m 20 "${auth[@]}" "$API/api/v1/analysis/runs/$run_id")
    st=$(echo "$r" | jqp "d['status']")
    echo "    status=$st" >&2
    case " $want " in *" $st "*) echo "$st"; return 0;; esac
    sleep 4
  done
  echo "timeout"; return 1
}

echo "[2] wait for analysts + debate (until PM interrupt)"
st=$(poll "awaiting_review completed failed")
if [[ "$st" == "awaiting_review" ]]; then
  echo "[3] HITL interrupt reached — resuming PM"
  curl -s -m 30 "${auth[@]}" -H 'Content-Type: application/json' \
    -X POST "$API/api/v1/analysis/runs/$run_id/resume" -o /dev/null -w "  resume HTTP %{http_code}\n"
  st=$(poll "completed failed")
fi

echo "[4] final run state"
run=$(curl -s -m 20 "${auth[@]}" "$API/api/v1/analysis/runs/$run_id")
echo "$run" | python3 -c "
import sys,json
d=json.load(sys.stdin)
print('  status     :', d.get('status'))
print('  mode       :', d.get('mode'), '  <-- MUST be \"live\" for a demo (not \"stub\")')
print('  conviction :', d.get('conviction'))
print('  cost_usd   :', d.get('cost_usd'))
print('  conf_band  :', d.get('confidence_band'))
print('  aggr_cred  :', d.get('aggregate_credibility'))
print('  contradictions:', len(d.get('contradictions') or []))
"

echo "[5] claims + provenance"
claims=$(curl -s -m 20 "${auth[@]}" "$API/api/v1/analysis/runs/$run_id/claims")
echo "$claims" | python3 -c "
import sys,json
d=json.load(sys.stdin)
n=len(d)
withev=sum(1 for c in d if c.get('evidence_ids'))
print(f'  claims: {n}   with >=1 evidence span: {withev}')
if n and withev==n: print('  PROVENANCE OK — every claim is cited')
elif n: print('  WARNING — some claims have no evidence')
else: print('  no claims returned')
"

echo
echo "Open in browser to eyeball the War Room + provenance drawer:"
echo "  $WEB/war-room/$run_id"
