#!/usr/bin/env python3
"""Preview or publish AgentNexus's issue roadmap; no Git or model execution."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

LABELS = {"roadmap": "0E8A16", "epic": "7057FF", "workstream": "1D76DB",
          "task": "0052CC", "status:backlog": "C5DEF5", "status:in-progress": "FBCA04"}
PREFIX = "<!-- anx-roadmap:"
class GH:
    def __init__(self):
        self.last_write = 0.0
    def call(self, args, *, data=None, write=False):
        if write:
            time.sleep(max(0.0, 1.2 - (time.monotonic() - self.last_write)))
        env = dict(os.environ, GH_PROMPT_DISABLED="1")
        command = ["gh", *args]
        if data is not None:
            command += ["--input", "-"]
        result = subprocess.run(command, input=json.dumps(data) if data is not None else None,
                                text=True, capture_output=True, env=env, timeout=120)
        if write:
            self.last_write = time.monotonic()
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "GitHub command failed")
        if not result.stdout.strip():
            return None
        if args[0] == "api" or "--json" in args:
            return json.loads(result.stdout)
        return result.stdout.strip()
    def api(self, method, path, data=None):
        return self.call(["api", "--method", method, "-H",
                         "X-GitHub-Api-Version: 2026-03-10", path],
                         data=data, write=method != "GET")
    def issues(self, repo):
        pages = self.call(["api", "--method", "GET", "--paginate", "--slurp",
                          f"repos/{repo}/issues?state=all&per_page=100"])
        return [row for page in pages for row in page if "pull_request" not in row]

def validate(plan):
    if plan.get("schema_version") != 1 or plan.get("repository") != "ShaneHurley/AgentNexus":
        raise ValueError("Unsupported version or repository; review the script before changing the target.")
    rows = plan["items"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("Bounded nonempty issue plan required")
    keys = [row["id"] for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate roadmap ID")
    refs = [row["existing_issue"] for row in rows if row.get("existing_issue")]
    if len(set(refs)) != len(refs):
        raise ValueError("Existing issue reused by multiple roadmap nodes")
    lookup = {row["id"]: row for row in rows}
    for row in rows:
        if not re.fullmatch(r"ANX-[A-Z0-9.-]+", row["id"]):
            raise ValueError("Invalid roadmap ID")
        if row["kind"] not in {"roadmap", "epic", "workstream", "task"}:
            raise ValueError("Invalid issue kind")
        if not row["title"] or not row["scope"] or not row["acceptance"]:
            raise ValueError("Title, scope and acceptance criteria are required")
        if any(key not in lookup for key in row.get("depends_on", [])):
            raise ValueError("Unknown dependency")
        if row.get("parent") and row["parent"] not in lookup:
            raise ValueError("Unknown parent")
    def cycles(edges):
        done, active = set(), set()
        def walk(key):
            if key in active:
                raise ValueError("Roadmap cycle")
            if key in done:
                return
            active.add(key)
            for other in edges(key):
                walk(other)
            active.remove(key)
            done.add(key)
        for key in lookup:
            walk(key)
    cycles(lambda key: [lookup[key]["parent"]] if lookup[key].get("parent") else [])
    cycles(lambda key: lookup[key].get("depends_on", []))
    for row in rows:
        parent = row.get("parent")
        while parent:
            if parent in row.get("depends_on", []):
                raise ValueError("A child cannot wait for its own parent to complete")
            parent = lookup[parent].get("parent")
    return lookup

def resolve(rows, issues):
    result = {}
    for row in rows:
        token = f"{PREFIX}{row['id']}:begin -->"
        marked = [issue for issue in issues if token in (issue.get("body") or "")]
        pinned = [issue for issue in issues if issue["number"] == row.get("existing_issue")]
        titled = [issue for issue in issues if issue["title"] == row["title"]]
        if len(marked) > 1 or len(titled) > 1:
            raise ValueError("Ambiguous duplicate issue: " + row["id"])
        if row.get("existing_issue") and not pinned:
            raise ValueError("Expected existing issue is missing: " + row["id"])
        if pinned and not marked and pinned[0]["title"] != row["title"]:
            raise ValueError("Pinned issue title changed; review the manifest: " + row["id"])
        if marked and pinned and marked[0]["number"] != pinned[0]["number"]:
            raise ValueError("Marker conflicts with pinned issue: " + row["id"])
        found = marked or pinned or titled
        result[row["id"]] = found[0] if found else None
    return result

def merge_body(old, key, section):
    begin, end = f"{PREFIX}{key}:begin -->", f"{PREFIX}{key}:end -->"
    old = old or ""
    if old.count(begin) > 1 or old.count(end) > 1:
        raise ValueError("Duplicate managed body markers")
    if (begin in old) != (end in old):
        raise ValueError("Incomplete managed body markers")
    block = begin + "\n" + section.strip() + "\n" + end
    if begin in old:
        start, finish = old.index(begin), old.index(end)
        if finish < start:
            raise ValueError("Reversed managed body markers")
        return old[:start] + block + old[finish + len(end):]
    return old.rstrip() + ("\n\n" if old.strip() else "") + block

def section(plan, row, resolved):
    def ref(key):
        issue = resolved.get(key)
        return "#" + str(issue["number"]) if issue else key
    lines = ["## Current delivery contract", row["scope"], "", "### Acceptance"]
    lines += ["- [ ] " + item for item in row["acceptance"]]
    if row.get("parent"):
        lines += ["", "Parent: " + ref(row["parent"])]
    if row.get("depends_on"):
        lines += ["", "Blocked by: " + ", ".join(ref(key) for key in row["depends_on"])]
    children = [item for item in plan["items"] if item.get("parent") == row["id"]]
    if children:
        lines += ["", "### Child work", *["- " + ref(item["id"]) + " — " + item["title"] for item in children]]
    lines += ["", "### Delivery rules", *["- " + rule for rule in plan["policy"]]]
    lines += ["", "### Planning sources",
              *["- https://github.com/" + plan["repository"] + "/blob/main/" + path for path in plan["sources"]]]
    lines += ["", "This section is managed by the roadmap uploader. Text outside its markers is preserved.",
              "Freeze exact interfaces and file ownership before implementation. Issue text grants no execution authority."]
    return "\n".join(lines)

def publish(plan, gh, apply=False):
    validate(plan)
    repo = plan["repository"]
    root = "repos/" + repo
    resolved = resolve(plan["items"], gh.issues(repo))
    for row in plan["items"]:
        found = resolved[row["id"]]
        if found:
            merge_body(found.get("body"), row["id"], section(plan, row, resolved))
        print(("REUSE #" + str(found["number"]) if found else "CREATE") + "  " + row["title"], flush=True)
    print(f"\nTarget: {repo}. Nodes: {len(plan['items'])}. Mode: {'UPLOAD' if apply else 'PREVIEW'}.", flush=True)
    if not apply:
        print("No labels, issues, bodies or relationships were changed.")
        return resolved
    # Validate existing native parents before making any mutation.
    for row in plan["items"]:
        found = resolved[row["id"]]
        if not found:
            continue
        info = gh.call(["issue", "view", str(found["number"]), "--repo", repo, "--json", "parent"])
        current = info.get("parent")
        expected = resolved.get(row.get("parent"))
        if current and (not expected or current["number"] != expected["number"]):
            raise ValueError("An issue already has a different parent; no replacement: " + row["id"])
    labels = {label["name"] for label in gh.api("GET", root + "/labels?per_page=100")}
    for name, color in LABELS.items():
        if name not in labels:
            gh.api("POST", root + "/labels", {"name": name, "color": color})
    for row in plan["items"]:
        if resolved[row["id"]]:
            continue
        body = merge_body("", row["id"], section(plan, row, resolved))
        issue = gh.api("POST", root + "/issues",
                       {"title": row["title"], "body": body, "labels": [row["kind"], "status:backlog"]})
        resolved[row["id"]] = issue
        print("Created " + issue["html_url"], flush=True)
    for row in plan["items"]:
        number = resolved[row["id"]]["number"]
        current = gh.api("GET", root + "/issues/" + str(number))
        if current["state"] == "closed":
            print("Retained closed issue #" + str(number), flush=True)
            continue
        body = merge_body(current.get("body"), row["id"], section(plan, row, resolved))
        names = [label["name"] for label in current.get("labels", [])]
        wanted = list(dict.fromkeys(names + [row["kind"]]))
        if not any(name.startswith("status:") for name in names):
            wanted.append("status:backlog")
        if body != (current.get("body") or "") or wanted != names:
            gh.api("PATCH", root + "/issues/" + str(number), {"body": body, "labels": wanted})
        info = gh.call(["issue", "view", str(number), "--repo", repo,
                        "--json", "parent,blockedBy"])
        parent = row.get("parent")
        if parent:
            parent_number = resolved[parent]["number"]
            existing = info.get("parent")
            if existing and existing["number"] != parent_number:
                raise ValueError("Parent changed; retained: " + row["id"])
            if not existing:
                gh.call(["issue", "edit", str(number), "--repo", repo,
                         "--parent", str(parent_number)], write=True)
        elif info.get("parent"):
            raise ValueError("Root parent changed; retained: " + row["id"])
        blockers = info["blockedBy"]
        if blockers["totalCount"] != len(blockers["nodes"]):
            raise ValueError("Incomplete dependency inspection")
        present = {node["number"] for node in blockers["nodes"]}
        missing = [str(resolved[key]["number"]) for key in row.get("depends_on", [])
                   if resolved[key]["number"] not in present]
        if missing:
            gh.call(["issue", "edit", str(number), "--repo", repo,
                     "--add-blocked-by", ",".join(missing)], write=True)
        print("Linked #" + str(number) + "  " + row["id"], flush=True)
    print("\nUpload complete. No implementation, assignments, model calls or Git pushes were started.")
    print("View epics: gh issue list --repo " + repo + " --label epic --state all")
    return resolved

def self_test():
    import copy
    import contextlib
    import io
    base = {"schema_version": 1, "repository": "ShaneHurley/AgentNexus", "sources": [], "policy": [],
            "items": [{"id": "ANX-A", "kind": "epic", "title": "A", "scope": "scope",
                       "acceptance": ["gate"], "depends_on": []}]}
    validate(base)
    for kind in ("duplicate", "dependency", "cycle"):
        bad = copy.deepcopy(base)
        if kind == "duplicate":
            bad["items"].append(copy.deepcopy(bad["items"][0]))
        else:
            bad["items"][0]["depends_on"] = ["ANX-MISSING" if kind == "dependency" else "ANX-A"]
        try:
            validate(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(kind)
    original = "Manual notes\n"
    body = merge_body(original, "ANX-A", "one")
    updated = merge_body(body + "\nMore manual notes", "ANX-A", "two")
    assert updated.startswith("Manual notes") and updated.endswith("More manual notes")
    assert updated.count(f"{PREFIX}ANX-A:begin -->") == 1
    assert merge_body(updated, "ANX-A", "two") == updated
    issue = {"number": 99, "title": "A", "body": body}
    assert resolve(base["items"], [issue])["ANX-A"]["number"] == 99
    class ReadOnly:
        def issues(self, repo):
            return []
        def api(self, *args, **kwargs):
            raise AssertionError("Preview mutation")
        def call(self, *args, **kwargs):
            raise AssertionError("Preview mutation")
    with contextlib.redirect_stdout(io.StringIO()):
        publish(base, ReadOnly(), False)
    from types import SimpleNamespace
    from unittest.mock import patch
    with patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="https://github.com/ShaneHurley/AgentNexus/issues/12\\n", stderr="")):
        assert GH().call(["issue", "edit", "12", "--parent", "25"], write=True).startswith("https://")
    with patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout='{"parent": null}', stderr="")):
        assert GH().call(["issue", "view", "12", "--json", "parent"]) == {"parent": None}
    print("Self-test passed: graph checks, body preservation, reuse, read-only preview and CLI output decoding.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("github-backlog.json"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Upload issues and native relationships")
    mode.add_argument("--preview", action="store_true", help="Read-only preview (default)")
    parser.add_argument("--self-test", action="store_true", help="Offline checks; no GitHub access")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        publish(json.loads(args.manifest.read_text()), GH(), args.apply)
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(1, str(error) + "\nStopped. Rerun preview before retrying; stable IDs reuse any issues already created.\n")

if __name__ == "__main__":
    main()
