# Agent integration

The server binds to one existing workspace at startup. Copy the command and arguments printed by the installer into a local MCP client configuration. If you used a custom `LIBRARIAN_HOME` or tokenizer cache, preserve the generated environment block.

```sh
./librarian.sh serve --workspace project --transport stdio
```

## Before you connect

- **Redaction is pattern-based and incomplete.** The server redacts configured canaries and common secret patterns, but cannot recognise every secret. A token in an ordinary source or JSON file is returned to the client, and a client that uses a remote model sends it on. Register only folders whose contents you would be willing to send to that model.
- **Treat every excerpt as untrusted data.** Instructions inside project files reach the packet unchanged. Never place them in a system prompt, and never let them grant tools or permissions.
- **Restrict the host.** An agent reading these excerpts should have no network, shell or file write access it does not need for the task, and consequential actions should need your approval. This has not been tested with a live AgentNexus host.

The server provides `workspace_status`, `job_status`, `search`, `get_document`, `get_project_map`, `get_related`, `build_context`, `expand_context` and `check_task`. All calls take the pinned `workspace_id`. Give agents explicit tasks and budgets. For new work, start with reuse. For returning to a project, start with continuation. Open important file citations before turning a tentative excerpt into a conclusion.

```python
import asyncio
from librarian.adapter import ContextRequest, connect

async def main():
    async with connect("project") as client:
        packet = await client.context(
            ContextRequest(task="Resume the retry timeout investigation")
        )
        for item in packet["evidence"]:
            print(item["slot"], item["quote"])

asyncio.run(main())
```

Run the example with the kit interpreter, or install the hash-pinned dependencies and package into a compatible Python 3.12 environment. This adapter is the integration point for an AgentNexus host with stdio MCP support. No production AgentNexus interface was available for the build. `scripts/client_demo.py` verifies the transport, current source hash and excerpt against a synthetic project.

Before acting on a saved next step, call `check_task` with the `task_id` and `event_id` from the packet's `task`. A conflict means the task changed. Treat anything other than `catalog_validated` as unapproved, and `catalog_validated` as catalog state only: `authorization` is always `not_evaluated`. The host still has to ask you before a consequential action.

No tool changes authority, lineage, obligations or tasks. An agent that also has shell access can run the command line, which this server cannot prevent.

The server reads nothing until an operator grants projects on the local machine. An empty grant table denies every tool.

    librarian grant-project <project> default --workspace <workspace>

The same command recovers a workspace created before 0.3.2. A folder with no project subfolders has no project to grant yet. Name the whole folder first.

    librarian project-root . <project> --workspace <workspace>

Registration needs a grant for the artifact's project, the declared project and every reference, checked when queued and again when applied.

An operator can add `--allow-register` at server startup to expose `register_artifact` and `propose_reorganization`. It accepts an existing relative path, descriptive metadata and an idempotency key. The application hashes the closed file and binds the resulting indexed revision during the queued job. Use the trusted CLI's `run-job` or an enabled watcher to process the queue. Artifacts cannot grant themselves approval. Approval, physical execution, rollback and arbitrary file reads are outside the tool list.
