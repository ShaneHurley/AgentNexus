# Modes

IDE mode: you are the clock. Use `mark3 scout`, `mark3 map verify`, `mark3 plan check`, `mark3 dispatch`, `mark3 witness`. No model is a scheduler.
Command line: `mark3_queue.py` ticks the dependency graph (cap 3 running, 2 writers) with no model call; the SQLite store in `~/.mark3/state.sqlite` holds nodes and receipts.
Repair: at most 2 rounds, same session resumed; BROKEN is never retried. Unattended acceptance stays off.
