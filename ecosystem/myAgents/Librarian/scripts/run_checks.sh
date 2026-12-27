#!/bin/sh
# Run from an extracted Review Kit: sh run_checks.sh
# Exit 0 pass, 1 failed check, 3 missing prerequisite.
set -u
cd -- "$(dirname -- "$0")" || exit 1
missing=0
need() { printf 'Missing prerequisite: %s\n' "$1"; missing=3; }
command -v python3.12 >/dev/null 2>&1 || need python3.12
command -v git >/dev/null 2>&1 || need git
if command -v shasum >/dev/null 2>&1; then sums="shasum -a 256"
elif command -v sha256sum >/dev/null 2>&1; then sums=sha256sum
else sums=; need "shasum or sha256sum"; fi
if [ -n "$sums" ]; then $sums -c SHA256SUMS >/dev/null || exit 1; fi
[ -d "${NEXUS_WHEELHOUSE:-}" ] || need "NEXUS_WHEELHOUSE (folder of locked wheels)"
[ -d "${TIKTOKEN_CACHE_DIR:-}" ] || need "TIKTOKEN_CACHE_DIR (folder holding the pinned cl100k_base vocabulary)"
command -v python3.12 >/dev/null 2>&1 || exit 3
python3.12 -IB source/scripts/release_kit.py check .
code=$?
[ "$code" -ne 0 ] && exit "$code"
exit "$missing"
