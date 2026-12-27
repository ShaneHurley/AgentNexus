# Mark 2 · Portable Daily Coder

Mark 2 is a standalone coding runtime with proportional workflows, focused agent instructions, exact tool grants, durable evidence, and separate history for each repository.

**Active development root**: `mark2test/` (historical `mark 2/` is legacy and must not be used or selected).

## Quick Start & Installation

Python 3.10+ is required.

### 1. Build and Install Active Version
From the `mark2test` directory, build the wheel, create an isolated virtual environment, and verify the installation:

```sh
python scripts/build_release.py --internal --install --verify --set-active
```

This creates a validated installation in `mark2test/dist/` (e.g. `g04-g05-20261108`) and points `dist/active_installation` to it.

For editable development in an existing environment:
```sh
pip install -r requirements-dev.txt
pip install --no-build-isolation -e .
```

### 2. Runtime Selection & Bridge Configuration
The Daily Coder bridge (`ide-bridge daily-coder mark2 -- <command>`) selects the active Mark 2 runtime without ambient PATH fallback:
- **Default**: The bridge inspects `mark2test/dist/` and uses `dist/active_installation` or the newest validated build.
- **Explicit Override**: Set `export MARK2_INSTALLATION_DIR=/absolute/path/to/mark2test/dist/<build>`.
- The bridge fails closed if validation fails (e.g. nonzero exit code, timeout, tampered runtime hash, or path escape).

### 3. Confirming Which Version is Running
Run the installed launcher or bridge diagnostics:
```sh
# Using installed executable:
./dist/g04-g05-20261108/venv/bin/mark2 validate

# Using bridge diagnostics:
ide-bridge doctor
```
Expected output confirms `status: "VALID"`, `runtime_hash`, `resource_hash`, and 111 packaged assets.

### 4. What to Do When Validation Fails
If `mark2 validate` reports a mismatch or exit code failure:
1. Check that `PYTHONPATH` is not pointing to an outdated or legacy source.
2. Verify repository integrity: `python scripts/validate_resources.py && python scripts/generate_projections.py --check`.
3. Rebuild the installation: `python scripts/build_release.py --internal --install --verify --set-active`.

### 5. Simple Offline Test
Inspect and initialize a repository without network requests:
```sh
python bootstrap.py inspect --project /path/to/repo --json
python bootstrap.py init --project /path/to/repo --host generic --preview
# Apply returned transaction:
python bootstrap.py init --project /path/to/repo --apply-transaction <ID> --expected-hash <HASH>
```

Or perform an offline task run:
```sh
mark2 run --project /path/to/repo --objective "Update config" --criterion "Config updated" --execution-mode local
```

### 6. Continuing Work After Terminal Restart
Mark 2 preserves tasks durably in SQLite. To resume interrupted work:
```sh
mark2 continue --project /path/to/repo --task <task-id>
```
Or through the bridge:
```sh
ide-bridge daily-coder mark2 -- continue --project /path/to/repo --task <task-id>
```
Task continuation restores validated configuration and execution limits. Continuing a task created under a different installation fails closed with actionable launcher commands (`TASK_INSTALLATION`).

### 7. Workflow Qualification Boundaries
The following capabilities require explicit authorization or local prerequisites:
- **Docker Isolation**: Requires local Docker daemon and digest-pinned worker image.
- **Live Provider Dispatch**: Requires valid API credentials and explicit authorization (`MARK2_LIVE_PROVIDER_AUTHORIZED=1`).
- **Second-Host Certification**: Multi-host qualification remains tracked under G11/G15.

---

## Reference Documentation

| Reference | Purpose |
|---|---|
| [Quickstart](docs/quickstart.md) | Install, initialize, activate and execute |
| [Architecture](docs/architecture.md) | Runtime boundaries and evidence semantics |
| [Evidence-Backed Acceptance](docs/evidence-backed-acceptance.md) | Verification bundles, intent alignment, and honest simulation |
| [Compatibility](docs/compatibility.md) | Implemented paths and qualification limits |
| [Troubleshooting](docs/troubleshooting.md) | Specific blockers and safe recovery |
| [Migration](docs/migration.md) | Source lineage and preserved legacy history |
| [Implementation report](docs/implementation-status.md) | Actual tests and remaining gates |

Development verification:
```sh
python -m pytest -q -p no:cacheprovider --lane offline
python scripts/validate_resources.py
python scripts/generate_projections.py --check
```
