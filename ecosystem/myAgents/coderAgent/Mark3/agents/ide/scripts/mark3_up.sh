#!/bin/bash
# mark3 up: start the AgentNexus chat dashboard and the senior design wheel bench dashboard,
# check the board links, open both in the browser, and stop both on Ctrl-C.
NEXUS="${MARK3_NEXUS:-$(cd "$(dirname "$0")/../../.." && pwd)}"
if [ -z "${MARK3_NEXUS:-}" ] && [ -d "$NEXUS/../../../AgentNexus/gui" ]; then NEXUS="$(cd "$NEXUS/../../../AgentNexus" && pwd)"; fi
SENIOR="${MARK3_SENIOR:-$NEXUS/../projects/seniordesign}"
OPENOCD="$HOME/.espressif/tools/openocd-esp32/v0.12.0-esp32-20251215/openocd-esp32/bin/openocd"
LOGS="$HOME/.mark3/up"; mkdir -p "$LOGS"
PIDS=()
stop() { echo; echo "Stopping..."; for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; wait 2>/dev/null; echo "Stopped."; exit 0; }
trap stop INT TERM
busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
waitport() { for _ in $(seq 1 40); do busy "$1" && return 0; sleep 0.25; done; return 1; }
line() { printf '%-6s %s\n' "$1" "$2"; }

echo "== Starting =="
PY="$NEXUS/.venv/bin/python"; [ -x "$PY" ] || PY=python3
if busy 8866; then line ok "AgentNexus dashboard already running on 8866"
else (cd "$NEXUS/gui" && exec "$PY" -m agent_dashboard) >"$LOGS/nexus.log" 2>&1 & PIDS+=($!)
  waitport 8866 && line ok "AgentNexus dashboard  http://127.0.0.1:8866" || line FAIL "AgentNexus dashboard did not start (see $LOGS/nexus.log)"; fi
if busy 8765; then line ok "Wheel bench dashboard already running on 8765"
else (cd "$SENIOR" && exec python3 docs/board-bring-up/serve-wheel-dashboard.py) >"$LOGS/wheel.log" 2>&1 & PIDS+=($!)
  waitport 8765 && line ok "Wheel bench dashboard http://127.0.0.1:8765" || line FAIL "Wheel dashboard did not start (see $LOGS/wheel.log)"; fi

echo; echo "== Board links (read-only, nothing moves) =="
USB=$(ioreg -p IOUSB -l -w 0 2>/dev/null | grep '"USB Product Name"' | sed 's/.*= "//;s/"$//')
echo "$USB" | grep -qi stlink && line ok "ST-LINK probe on USB" || line NO "ST-LINK not seen on USB (plug in the probe)"
echo "$USB" | grep -qiE 'esp32|jtag|usb.?serial|cp210|ch34' && line ok "ESP32 board on USB: $(echo "$USB" | grep -iE 'esp32|jtag|serial|cp210|ch34' | head -1)" || line NO "No ESP32 board seen on USB"
if [ -x "$OPENOCD" ] && echo "$USB" | grep -qi stlink; then
  OUT=$("$OPENOCD" -c 'gdb port disabled; tcl port disabled; telnet port disabled' -f interface/stlink.cfg -c 'transport select swd' -f target/stm32u3x.cfg \
        -c 'adapter speed 100; init; echo "ID [read_memory 0xe0044000 32 1] SIG [read_memory 0x20000100 32 1]"; shutdown' 2>&1)
  V=$(echo "$OUT" | grep -o 'Target voltage: [0-9.]*' | awk '{print $3}')
  ID=$(echo "$OUT" | grep -o 'ID 0x[0-9a-f]*' | awk '{print $2}'); SIG=$(echo "$OUT" | grep -o 'SIG 0x[0-9a-f]*' | awk '{print $2}')
  if [ -n "$ID" ]; then line ok "Wheel STM32 answers over SWD: id $ID, ${V:-?} V, firmware V$(( ${SIG:-0} & 0xff ))"
    case "$SIG" in 0x5748443*) ;; *) line LOOK "Diagnostic firmware not found on the wheel board";; esac
  else line NO "Wheel STM32 did not answer over SWD (check P1 wiring and 3.3 V)"; fi
fi
ls /dev/cu.usb* /dev/cu.wchusb* 2>/dev/null | sed 's/^/       serial port: /'
echo; echo "Open the wheel dashboard and press Refresh board, then Read TMC2226 with 12 V on."
open http://127.0.0.1:8866 http://127.0.0.1:8765 2>/dev/null
[ ${#PIDS[@]} -eq 0 ] && { echo "Both were already running. Nothing to stop."; exit 0; }
echo "Running. Press Ctrl-C to stop both."
wait
