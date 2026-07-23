#!/usr/bin/env bash
# Demo-day pre-flight — run ~30 min before a live panel demo.
# Verifies production is up, warm, and reachable. Does NOT verify live-vs-stub
# mode (that needs an authed run — do the warm-up run and confirm no stub banner).
set -uo pipefail

API="${QUORUM_API_URL:-https://new-code-fin-api.fly.dev}"
WEB="${QUORUM_WEB_URL:-https://quorum.intelliforge.tech}"
fail=0

check() { # label url expected
  local label="$1" url="$2" expect="$3"
  local out code time
  out=$(curl -sL -m 25 -o /dev/null -w "%{http_code} %{time_total}" "$url" 2>&1)
  code="${out% *}"; time="${out#* }"
  if [[ "$code" == "$expect" ]]; then
    printf "  OK   %-22s %s  (%ss)\n" "$label" "$code" "$time"
  else
    printf "  FAIL %-22s got %s want %s\n" "$label" "$code" "$expect"; fail=1
  fi
}

echo "== Quorum demo pre-flight =="
echo "API: $API"
echo "WEB: $WEB"
echo

echo "[1] API health"
health=$(curl -sL -m 25 "$API/health" 2>&1)
echo "  $health"
echo "$health" | grep -q '"status":"ok"' && echo "  OK   status ok" || { echo "  FAIL status not ok"; fail=1; }
echo "$health" | grep -q '"db":"up"'      && echo "  OK   db up"      || { echo "  FAIL db down"; fail=1; }
echo "$health" | grep -q '"redis":"up"'   && echo "  OK   redis up"   || { echo "  FAIL redis down"; fail=1; }
# Live-mode assertion — the demo must NOT run in stub mode (no stub banner, real data).
if echo "$health" | grep -q '"mode":"live"'; then
  echo "  OK   mode live (no stub)"
elif echo "$health" | grep -q '"mode":"stub"'; then
  echo "  FAIL mode STUB — LLM/ingestion keys missing; demo would show stub banner"; fail=1
else
  echo "  WARN mode field absent — deploy latest API to enable live-mode check"
fi
echo

echo "[2] Reachability + warm-up (second call should be faster)"
check "frontend (warm-up)" "$WEB/" 200
check "frontend (2nd hit)"  "$WEB/" 200
check "api /api/v1/health"  "$API/api/v1/health" 200
echo

echo "[3] Manual checklist — verify by eye in the browser:"
cat <<'EOF'
  [ ] Signed in, correct Clerk org selected in sidebar
  [ ] Ran ONE warm-up analysis (AAPL) end-to-end — NO stub banner visible
  [ ] Warm-up run paused at PM, resumed in War Room (HITL interrupt works)
  [ ] Clicked a claim -> provenance drawer shows evidence span
  [ ] Generated + downloaded a report (R2 signed URL opens)
  [ ] Journal shows seeded decisions + calibration chart
  [ ] A pre-recorded completed run URL is open in a spare tab (fallback)
  [ ] Browser 100% zoom, dark mode, sidebar collapsed on run page
EOF
echo
if [[ "$fail" == "0" ]]; then echo "PRE-FLIGHT PASSED (automated checks)."; else echo "PRE-FLIGHT HAS FAILURES — fix before demo."; fi
exit "$fail"
