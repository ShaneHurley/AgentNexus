#!/usr/bin/env python3
"""Archive entry point; inspect/preview need only Python 3.10+ stdlib."""
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    raise SystemExit("Mark 2 requires Python 3.10 or newer")
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from mark2.cli import main

raise SystemExit(main())
