#!/bin/bash
# Commits everything, gathers the sibling folders into ecosystem/, and makes the result the latest commit on main.
# Usage: bash tools/publish.sh MESSAGE_FILE
# GitHub's own commits stay in the history, but this tree wins. It never force-pushes, and asks before it pushes.
set -euo pipefail
[ -f "${1:-}" ] || { echo "usage: bash tools/publish.sh MESSAGE_FILE" >&2; exit 2; }
message="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
cd "$(dirname "$0")/.."
. .githooks/guard.sh
stop() { echo "STOPPED: $*" >&2; exit 1; }

git_dir="$(git rev-parse --git-dir)"
[ ! -e "$git_dir/index.lock" ] || stop "another Git program is using this repo ($git_dir/index.lock)"
[ ! -e "$git_dir/MERGE_HEAD" ] || stop "a merge is already half done"
for d in myAgents Orchstrations workshop tests/AgentNexus; do [ -d "../$d" ] || stop "../$d is missing"; done

echo "1/5 Fetching GitHub's main"
git fetch --quiet origin main
stamp="$(date +%Y%m%d-%H%M%S)"
git branch -f "backup/before-publish-$stamp" HEAD

echo "2/5 Gathering agents, tests, recipes and workshop into ecosystem/"
for d in myAgents Orchstrations workshop tests/AgentNexus; do
  mkdir -p "ecosystem/$d"
  rsync -a --delete --exclude=.git --exclude=node_modules --exclude='.venv*' --exclude=__pycache__ \
    --exclude=.pytest_cache --exclude=.DS_Store --exclude=dist --exclude=build --exclude='*.egg-info' \
    --exclude=.daily-coder --exclude=runs --exclude=workspace --exclude='*.sqlite*' --exclude='*.db' \
    --exclude=.env --exclude='*.pyc' --exclude='*.log' --exclude='*.token' --exclude=secrets.json \
    "../$d/" "ecosystem/$d/"
done

echo "3/5 Staging and checking for private files and keys"
git add -A
git add -f ecosystem          # test fixtures use endings that .gitignore skips; the list above is the filter
bad="$(git -c core.quotePath=false diff --cached --name-only --no-renames --diff-filter=ACM | private_paths || true)"
[ -z "$bad" ] || stop "private files are staged:
$bad"
keys="$(git diff --cached --no-ext-diff --no-textconv | leaked_keys || true)"
[ -z "$keys" ] || stop "real-looking API keys are staged, starting with: $keys"

echo "4/5 Committing on top of GitHub main (this version wins)"
git merge-base --is-ancestor main HEAD || stop "local main has commits this branch lacks"
tree="$(git write-tree)"
if ! git merge-base --is-ancestor origin/main HEAD; then
  # One commit with two parents: exactly these files, with GitHub's commits kept in the history.
  commit="$( { cat "$message"; printf '\nReplaces these commits from GitHub main. They stay in the history, but their changes are not in this version:\n\n'
    git log --format='- %h %s' HEAD..origin/main; } | git commit-tree "$tree" -p HEAD -p origin/main -F -)"
  git reset --quiet --soft "$commit"
elif [ "$tree" != "$(git rev-parse 'HEAD^{tree}')" ]; then
  git commit --quiet --no-verify -F "$message"      # the same checks already ran above
fi
git switch --quiet -C main

echo "5/5 Checking everything that would become public"
printf 'refs/heads/main %s refs/heads/main 0\n' "$(git rev-parse HEAD)" | sh .githooks/pre-push origin
echo; git log --oneline -3; git diff --shortstat origin/main HEAD
echo; echo "Nothing is on GitHub yet. This repo is PUBLIC. Undo point: backup/before-publish-$stamp"
printf 'Type push to publish: '; read -r answer || answer=""
[ "$answer" = push ] || { echo "Not pushed. When ready: git push origin main"; exit 0; }
git push origin main
echo "Done. main is now $(git rev-parse --short HEAD)"
