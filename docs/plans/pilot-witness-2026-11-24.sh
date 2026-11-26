#!/usr/bin/env bash
# pilot-witness.sh - hand-run acceptance witness for simpleIDE pilot tasks (unified plan, T7 step 10).
#
# Usage, from the project root and from a terminal outside any agent session:
#   pilot-witness.sh <slug> <frozen-sha> '<check command>' <frozen path>...
# Optional: HELDOUT='<command>' runs a held-out check in the same candidate worktree (LARGE tasks, D3).
# Optional: WITNESS_EVIDENCE=<dir> overrides ~/Documents/AgentNexus-evidence/pilot.
#
# Frozen paths are verifier files only: check code, expected fixtures and runner configuration.
# Never list the deliverable; the check reads it from the candidate commit.
#
# The last line of verdict.txt is the result: PASS (exit 0), FAIL (exit 1) or BROKEN (exit 2).
# verdict.txt is written once, after every check has run. Close a task only on PASS.
set -uo pipefail

if [ "$#" -lt 4 ]; then
  echo "usage: pilot-witness.sh <slug> <frozen-sha> '<check command>' <frozen path>..." >&2
  exit 2
fi
slug=$1; frozen=$2; check=$3; shift 3
[[ "$slug" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || { echo "BROKEN invalid task slug" >&2; exit 2; }
ev="${WITNESS_EVIDENCE:-$HOME/Documents/AgentNexus-evidence/pilot}/$slug"
cand="?"; rc="-"; held="-"; w=""

finish() {  # finish <PASS|FAIL|BROKEN> <reason>
  local code=2
  [ "$1" = PASS ] && code=0
  [ "$1" = FAIL ] && code=1
  if [ -n "$w" ] && [ -d "$w" ]; then
    git worktree remove --force "$w" >/dev/null 2>&1 || echo "warning: worktree cleanup failed: $w" >&2
  fi
  local log_sha="-"
  if [ -f "$ev/witness.log" ]; then
    if ! log_sha=$(shasum -a 256 "$ev/witness.log" | cut -d' ' -f1); then
      set -- BROKEN "cannot hash witness.log"
      code=2
      log_sha="-"
    fi
  fi
  local line="$1 slug=$slug candidate=$cand frozen=$frozen rc=$rc heldout=$held log_sha256=${log_sha:--} reason=$2"
  if ! printf '%s\n' "$line" > "$ev/verdict.txt"; then
    echo "BROKEN cannot write $ev/verdict.txt" >&2
    exit 2
  fi
  echo "$line"
  exit "$code"
}

mkdir -p "$ev" || { echo "BROKEN cannot create $ev" >&2; exit 2; }
rm -f "$ev/verdict.txt" "$ev/status.txt" "$ev/verifier-diff.txt" "$ev/witness.log" "$ev/heldout.log" || { echo "BROKEN cannot clear old verdict" >&2; exit 2; }

cand=$(git rev-parse --verify HEAD) || finish BROKEN "git rev-parse HEAD failed"
git cat-file -e "${frozen}^{commit}" 2>/dev/null || finish BROKEN "frozen commit not found"

status=$(git status --porcelain --untracked-files=all) || finish BROKEN "git status failed"
printf '%s' "$status" > "$ev/status.txt" || finish BROKEN "cannot write status.txt"
[ -z "$status" ] || finish FAIL "working tree not clean; commit the candidate first"

vdiff=$(git diff --name-only "$frozen" "$cand" -- "$@" ':(glob)**/conftest.py' ':(glob)**/pytest.ini' \
        ':(glob)**/pyproject.toml' ':(glob)**/setup.cfg' ':(glob)**/tox.ini') || finish BROKEN "git diff failed"
printf '%s' "$vdiff" > "$ev/verifier-diff.txt" || finish BROKEN "cannot write verifier-diff.txt"
[ -z "$vdiff" ] || finish FAIL "verifier or runner configuration changed since frozen commit"

w=$(mktemp -d) || finish BROKEN "mktemp failed"
rmdir "$w" || finish BROKEN "cannot prepare worktree path"
git worktree add --quiet --detach "$w" "$cand" || finish BROKEN "git worktree add failed"
git -C "$w" restore --source="$frozen" --staged --worktree -- "$@" || finish BROKEN "restore of frozen paths failed"

exec 3> "$ev/witness.log" || finish BROKEN "cannot open witness.log"
(cd "$w" && bash -c "$check") >&3 2>&1
rc=$?
case "$rc" in
  0) ;;
  126|127) finish BROKEN "check could not run (exit $rc)" ;;
  *) finish FAIL "check failed (exit $rc)" ;;
esac

if [ -n "${HELDOUT:-}" ]; then
  exec 4> "$ev/heldout.log" || finish BROKEN "cannot open heldout.log"
  (cd "$w" && bash -c "$HELDOUT") >&4 2>&1
  held=$?
  case "$held" in
    0) ;;
    126|127) finish BROKEN "held-out check could not run (exit $held)" ;;
    *) finish FAIL "held-out check failed (exit $held)" ;;
  esac
fi

finish PASS "frozen check passed on committed candidate"
