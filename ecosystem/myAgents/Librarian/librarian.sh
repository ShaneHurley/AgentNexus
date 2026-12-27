#!/bin/sh
set -eu
kit=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
if [ ! -x "$kit/.venv/bin/python" ]; then
    printf '%s\n' 'Run python3.12 scripts/deploy.py in the extracted kit first.' >&2
    exit 6
fi
exec "$kit/.venv/bin/python" -I -m librarian "$@"
