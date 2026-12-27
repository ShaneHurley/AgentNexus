---
name: m2
description: >-
  Shorthand alias for the Mark 2 thought and execution protocol (`/mark2`).
  Applies proportional workflows (XS/S/M/L/XL), value-of-information thought filters,
  and strict token efficiency to any coding request.
---

# Mark 2 Thought Protocol (`/m2`)

This is the shorthand slash command alias for `/mark2`. It executes the identical Mark 2 thought organization and token-efficiency protocol:

1. **Intake & Route Assessment**: Fast classification (`request_type`, `size`: XS/S/M/L/XL, `risk`, `uncertainty`, `workflow`).
2. **Value-of-Information (VOI)**: Only examine angles that could change the decision; eliminate conversational fluff and speculative searches.
3. **Bounded Context**: Exact line reads, targeted diffs, and deterministic checks.
4. **Observable Proof**: Immediate acceptance verification (`AC-xx`) with early turn termination.

See [full specification](../mark2/SKILL.md) for detailed guidelines.

--------------------------------------------------------------------------------

## Canonical Launcher & Installation

- **Installation Directory**: `mark2test/dist/gap1-gap2-20261108`
- **CLI Executable**: `mark2test/dist/gap1-gap2-20261108/venv/bin/mark2`
- **Bridge Command**: `ide-bridge daily-coder mark2 -- <command>` (configured via `MARK2_INSTALLATION_DIR=mark2test/dist/gap1-gap2-20261108`)
- **Direct Validation**: `mark2test/dist/gap1-gap2-20261108/venv/bin/mark2 validate`
- **Doctor Diagnostic**: `mark2test/dist/gap1-gap2-20261108/venv/bin/mark2 doctor`
