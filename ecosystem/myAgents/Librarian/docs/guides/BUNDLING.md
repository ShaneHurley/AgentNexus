# Close every change with a verified local copy

Start at a clean source checkout after each integration commit. Keep outputs outside the checkout. Include all new sources in the commit. Review tracked material for private information before sharing. The two commands below use Git, Python and a local wheelhouse. They do not use an AI service.

```sh
python3.12 -IB scripts/finish_change.py --out ../change-bundles --wheelhouse "$NEXUS_WHEELHOUSE"
python3.12 -IB scripts/finish_change.py --release --out ../release --wheelhouse "$NEXUS_WHEELHOUSE"
```

The first command creates a source checkpoint with its checksum and test receipt. The second builds a runtime ZIP and a review ZIP containing source and evidence from the same commit. This command intentionally keeps a candidate blocked when release evidence is missing. Exit 3 means blocked. Investigate a failure or missing check separately. Inspect the returned path and failed checks. Never infer publication approval from successful installation.

Set DELIVERY to the exact directory printed by the second command. Verify the files before opening them.

```sh
python3.12 -IB scripts/release_kit.py verify "$DELIVERY"
(cd "$DELIVERY" && shasum -a 256 -c SHA256SUMS)
```

Extract to a new private directory. Use the runtime for a disposable trial. For review, read the manifest, inspect the source, run the supplied checks and compare results against the saved receipt. Never overwrite a previous archive. The wheelhouse, personal project files, catalogs, untracked edits and unrelated directories are outside the checkpoint.
