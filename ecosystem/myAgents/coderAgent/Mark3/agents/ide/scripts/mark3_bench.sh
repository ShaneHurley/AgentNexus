#!/bin/bash
# Start the board bench, parent backend and test hub in one terminal.
set -o pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
NEXUS="${MARK3_NEXUS:-$(cd "$HERE/../../.." && pwd)}"
if [ -z "${MARK3_NEXUS:-}" ] && [ -d "$NEXUS/../../../AgentNexus/gui" ]; then NEXUS="$(cd "$NEXUS/../../../AgentNexus" && pwd)"; fi
SENIOR="${MARK3_SENIOR:-$NEXUS/../projects/seniordesign}"
MODE=
OPEN=yes
PREVIEW=no
for option in "$@"; do
  case "$option" in
    --sim|--live)
      if [ -n "$MODE" ] && [ "$MODE" != "${option#--}" ]; then
        echo 'mark3 bench: choose either --sim or --live' >&2; exit 2
      fi
      MODE="${option#--}" ;;
    --no-open) OPEN=no ;;
    --dry-run) PREVIEW=yes ;;
    --help|-h) echo 'Usage: mark3 senior bench [--sim | --live] [--no-open] [--dry-run]'; exit 0 ;;
    *) echo "mark3 bench: unknown option $option" >&2; exit 2 ;;
  esac
done
MODE="${MODE:-live}"
LOGS="$HOME/.mark3/bench"
BENCH_PORT=8770 BACKEND_PORT=8787 HUB_PORT=8780 BACKEND_HOST=0.0.0.0
BOARD_ARGS=()
if [ "$MODE" = sim ]; then
  BENCH_PORT=8870 BACKEND_PORT=8887 HUB_PORT=8880 BACKEND_HOST=127.0.0.1
  LOGS="$HOME/.mark3/bench-sim"
  BOARD_ARGS=(--sim)
fi
export MARK3_SENIOR="$SENIOR" MARK3_BENCH_PORT="$BENCH_PORT" MARK3_BACKEND_PORT="$BACKEND_PORT"
HUB="http://127.0.0.1:$HUB_PORT"
[ -f "$SENIOR/bench/run.sh" ] && [ -f "$SENIOR/backend/server.js" ] || {
  echo "mark3 bench: check MARK3_SENIOR ($SENIOR)" >&2; exit 2;
}
printf 'Senior Design (%s) — %s\nBoard bench: %s  Backend: %s  Hub: %s\n' "$MODE" "$SENIOR" "$BENCH_PORT" "$BACKEND_PORT" "$HUB"
[ "$PREVIEW" = no ] || exit 0

umask 077
mkdir -p "$LOGS" || exit 1
PIDS=() NAMES=()
stop() {
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null; done
  for pid in "${PIDS[@]}"; do wait "$pid" 2>/dev/null; done
}
trap stop EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
ready() { curl --noproxy '*' -fsS --max-time 1 "$1" 2>/dev/null | grep -Eq "$2"; }
start() { # name, port, health path, expected JSON pattern, log, cwd, executable and arguments
  local name=$1 port=$2 endpoint=$3 pattern=$4 log=$5 dir=$6; shift 6
  local url="http://127.0.0.1:$port" pid attempt
  if busy "$port"; then
    if ready "$url$endpoint" "$pattern"; then
      printf 'ok     %-22s already running at %s\n' "$name" "$url"
      return 0
    fi
    printf 'FAIL   %-22s port %s is occupied by a different service or mode\n' "$name" "$port" >&2
    return 1
  fi
  (cd "$dir" && exec "$@") >"$LOGS/$log" 2>&1 &
  pid=$!
  PIDS+=("$pid") NAMES+=("$name")
  for ((attempt=0; attempt<60; attempt++)); do
    kill -0 "$pid" 2>/dev/null || break
    if ready "$url$endpoint" "$pattern"; then
      printf 'ok     %-22s %s\n' "$name" "$url"
      return 0
    fi
    sleep 0.25
  done
  printf 'FAIL   %-22s did not start, see %s\n' "$name" "$LOGS/$log" >&2
  return 1
}

SIM_VALUE=false
[ "$MODE" = live ] || SIM_VALUE=true
if [ "$MODE" = live ] && busy 8765; then
  echo 'Port 8765 is busy. Close any standalone wheel dashboard before using the same ST-LINK in the live bench.'
fi
start "Board bench" "$BENCH_PORT" /api/state '"sim":[[:space:]]*'"$SIM_VALUE" bench.log "$SENIOR" \
  sh bench/run.sh --http "$BENCH_PORT" "${BOARD_ARGS[@]}" || exit 1
start "Parent backend" "$BACKEND_PORT" /api '"service":[[:space:]]*"medicycler-demo-backend"' backend.log "$SENIOR" \
  env PORT="$BACKEND_PORT" DEMO_HOST="$BACKEND_HOST" DEMO_DB="$LOGS/backend-db.json" node backend/server.js || exit 1
if [ -n "$AGENT_DASHBOARD_TOKEN" ] || ready http://127.0.0.1:8866/api/health '"service":[[:space:]]*"agent-dashboard"'; then
  NPY="$NEXUS/.venv/bin/python"; [ -x "$NPY" ] || NPY=python3
  start "Orchestration" 8866 /api/health '"service":[[:space:]]*"agent-dashboard"' nexus.log "$NEXUS/gui" \
    "$NPY" -m agent_dashboard --host 127.0.0.1 --port 8866 || exit 1
else
  echo 'Orchestration dashboard requires AGENT_DASHBOARD_TOKEN. Mark 3 terminal commands are available.'
fi
start "Test bench hub" "$HUB_PORT" /health '"board_port":[[:space:]]*'"$BENCH_PORT" hub.log "$SENIOR" \
  python3 "$HERE/mark3_bench.py" --port "$HUB_PORT" || exit 1
[ -f "$SENIOR/dist/index.html" ] || echo "Build the Parent website tab with 'npm run build' in $SENIOR."
if [ "$OPEN" = yes ] && command -v open >/dev/null; then open "$HUB/" 2>/dev/null || true; fi
[ ${#PIDS[@]} -gt 0 ] || exit 0
echo "Running. Logs in $LOGS. Press Ctrl-C to stop the services started here."
while true; do
  for i in "${!PIDS[@]}"; do
    if ! kill -0 "${PIDS[$i]}" 2>/dev/null; then
      printf 'FAIL   %s stopped. See %s\n' "${NAMES[$i]}" "$LOGS" >&2
      exit 1
    fi
  done
  sleep 1
done
