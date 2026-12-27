# A01 fresh-chat natural-language workflow

Task ID: `A01-FRESH-CHAT`

Objective: Prove the normal user experience: a fresh supported-host chat activates Mark 2 and completes a useful small task from a natural-language objective through the CLI/host workflow, not `run_m1_live_task.py`.

Author seat: Cursor Grok 4.6 orchestrator. Fresh-chat host: Composer 2.5 with only entrypoint/quickstart context.

Owned paths:
- this packet, ledger, START-HERE / NEXT-AGENT-PROMPT, requirement-audit A01, implementation-status / validation-report notes
- sanitized evidence under `handoff/qualification/`
- one disposable project outside the repository under `$HOME/.mark2-orchestrator/`

Invariants:
- Do not use `run_m1_live_task.py` as the A01 proof.
- Do not inspect credentials, login/logout, or use an API fallback.
- Re-read required quota windows before inference; stop if any required window is unavailable.
- Unknown provider outcomes must not be deleted from the state store.
- Mission writes and checks go through the gateway.

Acceptance checks:
- Fresh chat, generic host entry point, empty unrelated history.
- Natural-language `mark2 start`, host-authored plan, human authorization source, Docker verification, deterministic ACCEPTED.
- Independent project UUID and no Nexus path on the project import path.
