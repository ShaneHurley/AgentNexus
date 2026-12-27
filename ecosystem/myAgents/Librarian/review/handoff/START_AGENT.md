# Start the build

Keep the handoff folder in a writable project root. Use the parent folder as the working directory. Give the coding agent this request.

> Implement Nexus Librarian from handoff/BUILD_PLAN.md. Read the whole plan once. Start at the first unverified phase in BUILD_STATUS.md, or P00 if absent. Work through P13 in order. Use handoff/acceptance.py unchanged. Test each phase, record evidence and continue after each pass. Work only on project code and disposable fixtures. Never connect real files, accounts or paid services during this build. Default to read-only. Report failed or blocked checks honestly. Leave a runnable demo, a verification report and the next exact command.

## First three checks

1. Read BUILD_PLAN.md in full, including the acceptance matrix in §22. The manual is the implementation contract.
2. If the project root lacks BUILD_STATUS.md, copy handoff/BUILD_STATUS.template.md there. Keep handoff/ unchanged. The application itself has not been built.
3. From the root, run the following commands with Python 3.12. Verify the original kit before running its tests.

```sh
(cd handoff && shasum -a 256 -c SHA256SUMS)
python3.12 handoff/acceptance.py --self-test
```

The self-test verifies fixture generation only. The --through checks require the application and exercise its public CLI. They run a temporary fixture each time. Do not provide a real directory. The isolated test environment limits inherited settings but does not sandbox the code under test.

## If the session ends

> Read handoff/BUILD_PLAN.md and BUILD_STATUS.md. Verify the last passing checkpoint, resume the first incomplete phase and preserve all failures in the log. Do not scan or change personal files. Leave the next exact command before stopping.
