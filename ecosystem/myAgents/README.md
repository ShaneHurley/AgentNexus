# myAgents

A folder is an agent when it has an `agent.nexus` file. List them all with `./nexus agents` in AgentNexus. Skills such as myVoice live in `../mySkills`.

Each agent has its own local Git repository. Keep this parent folder as a directory.

- [Librarian](Librarian/docs/AGENTS_GUIDE.md) organizes copies, manages the registry and SQLite catalog, and retrieves reviewed answers.
- [AI Documenter](AI-Documenter/README.md) drafts keyed answers and compresses source excerpts.
- [Human Documenter](Human-Documenter/README.md) drafts guides, diagrams and comments. [Open the example](Human-Documenter/example/index.html).

Run both writers offline from this folder.

```sh
cd Librarian
./agents doctor
./agents document examples/dispatch reserve_questions
```

[Agent locations](Librarian/registry/locations.toml) · [Tests and oversight](Librarian/oversight/BUILD.md)
