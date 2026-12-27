#!/bin/sh
set -eu
cd "$(dirname "$0")"
py="$(pwd)/.venv/bin/python"
umask 077
target=$("$py" -IB oversight/stage_nexus_target.py --path)
echo "Review snapshot at $target"
dest=$(dirname "$target")
if [ "${1:-}" = "--dry-run" ]; then
  exec ./agents nexus run system-review "Audit AgentNexus and myAgents integration" --dry-run
fi
# Keep Nexus worktrees separate from Librarian state. Capture this run's
# identifier so concurrent jobs cannot supply another project's verdict.
result=0
./agents nexus run system-review "Audit AgentNexus and the three local agents" --project "$target" "$@" > "$dest/output.log" || result=$?
cat "$dest/output.log"
[ "$result" -eq 0 ] || exit "$result"
id=$(awk '/^Run [0-9]+-[0-9]+$/ {print $2; exit}' "$dest/output.log")
[ -n "$id" ] || exit 1
run="${NEXUS_HOME:-$HOME/.nexus}/runs/$id"
cp "$run/events.jsonl" "$run/run.json" "$run/out/"*.md "$dest/"
echo "Verdict at $dest/verdict.md"
