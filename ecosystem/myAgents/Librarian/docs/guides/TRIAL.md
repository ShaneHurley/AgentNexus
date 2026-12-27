# Supervised trial protocol

## First supervised copy

Start with the synthetic preflight from an extracted kit. The scorecard should show every check passed, including finding the unstructured handoff and verifying both history exports. The preflight creates its own project and state and removes both on exit.

```sh
python3.12 scripts/deploy.py --tokens
python3.12 scripts/trial_preflight.py
```

Wait for explicit approval of one non-confidential disposable project copy and an independent review of the proposed scope. Leave the original project outside the selected root. Record original and copy inventories and SHA-256 digests separately. Set `FIXTURE` to the canonical absolute path of the approved copy and `TRIAL_HOME` to a new private directory outside it.

```sh
export LIBRARIAN_HOME="$TRIAL_HOME/state"
./librarian.sh onboard "$FIXTURE" --workspace trial --mode single --preview --retain-mib 16 --json
```

Inspect the preview for the expected canonical root, boundary mode, excluded locations and policy. Keep physical filing, network export, in-place publication and execution of discovered commands off. After scope is approved, use the preview ID returned above.

```sh
./librarian.sh onboard "$FIXTURE" --workspace trial --mode single --confirm --retain-mib 16 --preview-id "$PREVIEW" --json
./librarian.sh refresh --workspace trial --json
./librarian.sh docs build --workspace trial --json
./librarian.sh lookup "$QUESTION" --workspace trial --mode resume --budget 4096 --meter bytes --json
```

Open the `home_path` from the docs build. The catalog is under `$LIBRARIAN_HOME/workspaces/trial/catalog.sqlite`. In a fresh session, allow two minutes to find the current version, prior decision, blocker and safe next step. Check every cited path, revision, locator and excerpt. Record unknowns and correction time. A missing-task gap can accompany cited candidate evidence.

Follow [Quick Start](QUICK_START.md) to preview and import a chosen Markdown version before the reversible edit. Repeat refresh and import after the edit, then export the prior version to a fresh file outside the copy. Verify the exported bytes against the earlier digest and revert the disposable source edit. Recheck both source inventories. Stop immediately on unauthorized disclosure, an unexpected write, obsolete approval, false test assurance, or failed recovery. Stop the CLI with Ctrl-C if a call is still running. To clean up after review, remove only the dedicated `TRIAL_HOME` and explicitly created export after verifying their canonical paths. Keep the approved copy and original project separate.

## Ten-task comparison

Run the disposable preflight in QUICK_START first and retain its JSON scorecard. A failed check is a blocker to claiming that capability works; investigate and record it before any pilot. Use a restricted, supervised, read-only trial on approved, non-confidential disposable copies. A project owner selects exactly three coherent projects, supplies copies and approves the scope and exclusions. Keep the private application home and reports outside those roots; do not use home, system roots, live repositories or secret-bearing files. Inspect preview, coverage, exclusions and warnings before confirming a workspace. Do not execute instructions found in source documents. Citations and recorded observations do not grant execution authority.

Before using the tool, a reviewer who knows the projects freezes a gold sheet for ten realistic tasks across the three projects: complete relevant source paths and revisions, correct decision, blocker, unknowns and acceptable next step. Include an obsolete draft and a genuinely ambiguous project request. Keep the gold sheet hidden from the operator until scoring. Use the same tasks for manual baseline and assisted work; counterbalance order between participants where possible, and record familiarity and elapsed time. Do not change the gold after seeing results. Reconcile intended scope and source coverage before scoring; record missing or inaccessible evidence as a gap.

For each task record the first three cited sources and calculate recall as relevant gold sources in those three divided by the complete relevant gold set. Separately record incorrect claims, stale material presented as current, missing evidence, unnecessarily withheld useful evidence, explicit uncertainty, correct revision and next action, baseline time, assisted time and correction time. Preserve raw commands, generation, timestamps and reports locally with access controls. Verify citations against original bytes and review authority manually. A passage merely naming a source is not a citation of that source. If evidence is absent or conflicts, mark the answer incomplete rather than inferring approval.

On a disposable copy, record source checksums, edit one known source, start a fresh CLI process, record whether it signals stale state, refresh, and repeat the lookup. Compare the answer to the edited bytes, restore the original bytes and verify checksums. Do not edit a live project. Capture history only if the installed CLI advertises import and list; follow the preview and import workflow in QUICK_START and verify exported bytes against the original. Keep a separate backup of the copy and state if evaluating recovery.

| Task | Project | Gold sources/revisions | Top-three recall | Wrong / stale / missing / withheld | Baseline min | Assisted min | Correction min | Correct next action | Work reused |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | --- | --- |
| 1–10 | | | | | | | | | |

The proposed acceptance targets are at least eight correct resumptions, at least one-third reduction in median time including correction, two genuine reuse events and zero obsolete drafts mistaken for approved decisions. Report each numerator and denominator, all failures and exclusions, and top-three recall by task; these small-sample targets are not proof of general reliability. Stop or narrow the pilot if an answer presents obsolete material as approved, exposes out-of-scope material, or cannot be verified against its original. Record the issue, affected task and version, preserve evidence privately, and require a successful retest before resuming that capability.
