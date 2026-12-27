#!/bin/sh
# No models or network. Pass one group for a targeted check.
set -eu
cd "$(dirname "$0")"
py="$(pwd)/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
target=${1:-all}
case "$target" in
 all|filing|extract|registry|oversight|ai|human|integration|benchmark|legacy) ;;
 *) echo 'Use all, filing, extract, registry, oversight, ai, human, integration, benchmark or legacy' >&2; exit 2;;
esac
check() { [ "$target" = all ] || [ "$target" = "$1" ]; }
if check filing; then "$py" -B -m unittest checks.test_filing; fi
if check extract; then "$py" -B -m unittest checks.test_extract; fi
if check registry; then "$py" -B -m unittest checks.test_releases; fi
if check oversight; then "$py" -B -m unittest checks.test_oversight; fi
if check ai; then (cd ../AI-Documenter && "$py" -B -m unittest discover -s tests); fi
if check human; then (cd ../Human-Documenter && "$py" -B -m unittest discover -s tests); fi
if check integration; then "$py" -B -m unittest checks.test_workflow; fi
if check benchmark; then "$py" -IB oversight/bench.py; fi
if [ "$target" = legacy ]; then "$py" -B -m unittest discover -s tests; fi
