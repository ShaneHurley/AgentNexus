# Guard the push, keep both histories

> **What happened next (26 December 2026):** the open checks below were then done on AgentNexus. `main` has no protection rules. The 30 unpushed commits contain no real API keys and no files on the private list. The two hooks now exist in `.githooks/`, with key scanning and `ruff`. `tools/publish.sh` replaces the manual commands in this report; it copies the sibling folders with a filter instead of `git archive`, because some have uncommitted work. Both were tested on Linux, not yet on your Mac.

**Yes, AgentNexus needs Git hooks, but only two small ones: a quick check at commit and a stricter check at push.** The push check matters more, because it is the last stop on your computer before code becomes public. To make your local branch the new tip of `main`, commit your work, run `git merge -s ours origin/main`, then push normally. That keeps your files exactly as they are, keeps the 7 commits that exist only on GitHub in the history, and needs no force-push. Code in sibling folders must be copied into the repo first, because Git cannot commit files that sit outside it. Before pushing, read those 7 commits and scan all 30 of your unpushed ones; the researchers could not see what the 7 contain.

## Two hooks catch accidents, and neither is a lock

A hook is a script Git runs automatically. A failing commit or push hook stops the action, but a commit hook can be skipped with `--no-verify` ([Git hooks](https://git-scm.com/docs/githooks)). In our tests in throwaway repos, the same flag also skipped the push hook. Checks on GitHub (CI) cannot be skipped that way, but they run after the code is already public.

| When | What to check |
|---|---|
| Commit | Private file paths, secrets in staged changes, `ruff` |
| Push | Private paths and secrets in every outgoing commit |
| CI on GitHub | All of the above, plus slow tests |
| Skip | Commit-message rules; tests or type checks at commit |

This split is our judgment, not a published standard. It rests partly on a gap we saw in the throwaway repos: **a clean merge or a cherry-pick brought in a private file without triggering the commit hook.** The push check caught the cherry-picked file, and also one that had been added and later deleted.

**You need your own list of private paths.** GitHub scans public repos for free ([secret scanning](https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning)), and by default it blocks recognised credentials in your pushes to public repos ([push protection](https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection)). Those pages describe credentials only, so a writing sample or state database would very likely get through. Not verified: push protection's size and time limits, and whether repo-level protection is free for public repos.

## Worktrees and agents can slip past hooks

**Install the hooks in Git's shared hooks folder, not through a relative `core.hooksPath` setting.** In our tests, a worktree on a branch without the hook files silently skipped the relative version and committed a private file. The shared copy blocked it. A fresh clone starts with no hooks, so installation has to be repeated there.

Plain shell scripts are enough for this list. For secrets, gitleaks works today but now gets [security patches only](https://github.com/gitleaks/gitleaks), so call it from one line you can swap later. Not verified: its current commands for scanning staged files and commit ranges, so check `gitleaks git --help`. The path-check scripts were tested on Linux with Git 2.43.0, not on macOS, and they do not yet include the secret scan or `ruff`.

Agents can use the same bypasses you can. Claude Code can refuse a command before it runs, but its documentation calls command filtering best-effort ([Claude Code hooks](https://code.claude.com/docs/en/hooks)). Not verified: whether that still works in bypass-permissions mode, and how Codex or Cursor behave. Antigravity was not researched. **The strongest control is simple: agents commit to branches, and only you push.**

## An "ours" merge replaces main without erasing it

The `ours` strategy keeps your version of every file and ignores the other side's changes. The similar-looking `-X ours` does not: it still brings in remote changes that don't conflict ([merge strategies](https://git-scm.com/docs/merge-strategies)). Force-pushing turns off Git's safety check and can drop commits from the remote ([git push](https://git-scm.com/docs/git-push)).

```sh
git fetch origin
git branch backup/remote-main origin/main
git branch backup/local-before HEAD
git log --oneline HEAD..origin/main     # read what you are superseding
git diff --stat HEAD...origin/main      # see which files those commits changed
git add -A --dry-run                    # preview; nothing is staged yet
git add -A && git diff --cached --stat  # review for private files
git ls-files -s | grep '^160000'        # should print nothing
git commit
git merge -s ours origin/main -m "Merge origin/main, keeping the local tree"
git diff --quiet HEAD^1 HEAD && echo "tree is exactly local"
git push origin HEAD:main               # no --force
```

The merge and push steps worked in throwaway repos; nothing was run on your real repo. **Commit first**, because the merge left out unstaged work and failed outright when changes were staged. GitHub advises against blanket `git add` ([sensitive data guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)), so stop at the preview if anything looks unfamiliar, and stage folder by folder instead.

If the push is rejected, fetch and look again; don't force it. Not verified: whether `main` has protection rules that block direct pushes or merge commits. Either rule would stop this route.

Afterwards, Git treats the 7 commits as merged, so merging them again does nothing. If one holds a fix you want, bring it back with `git cherry-pick <commit>`.

## Copy sibling folders in, without their .git

**A reviewed copy is the best default for one developer.** This is judgment; no source ranks the options for solo work. If a sibling folder is its own Git repo, commit its work, then export only its tracked files:

```sh
mkdir -p agents/<name>
git -C ../myAgents/<name> archive HEAD | tar -x -C agents/<name>
```

In a throwaway test this left out an ignored `.env`, but it will not remove secrets that are already tracked. Never add a folder that still contains `.git`: in our test, Git stored only a pointer, and a fresh clone got an empty folder. For a folder that isn't a Git repo, copy it without `.env`, `.git` and `node_modules`.

If you want to keep syncing a sibling repo, use `git subtree add --squash`. Without `--squash`, a deleted `.env` from the sibling's past ended up in the main repo's history. Not verified: whether your Git includes `subtree`.

The siblings' sizes, licences and secrets were not inspected. GitHub blocks files over **100 MiB** ([large files](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)).

## Conclusion

The merge is the low-risk step, since the backup branches let you retrace it. The push is not. Once private data is public, forks and existing clones keep it, and old commits can stay reachable even after a force-push ([sensitive data guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)). An `ours` merge hides nothing either: every earlier commit remains readable.

So the order is: install the path check with your real private paths, copy in and review the sibling code, scan the 30 unpushed commits, then merge and push. A secret found before the push can be removed privately; one found afterwards has to be revoked.
