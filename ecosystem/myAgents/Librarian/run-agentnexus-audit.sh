#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec "$(pwd)/.venv/bin/python" -IB oversight/agentnexus_full_run.py "$@"
