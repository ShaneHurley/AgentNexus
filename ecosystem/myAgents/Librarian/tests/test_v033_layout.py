"""Tests for Card 04 read-only `layout` preview."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from librarian import scope, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for

ROOT = Path(__file__).resolve().parents[1]



def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(root).as_posix()
            st = p.stat()
            out[rel] = (st.st_mode & 0o777, hashlib.sha256(p.read_bytes()).hexdigest())
    return out


class LayoutPreviewTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nexus layout café ")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.home = self.tmp / "home"
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home

    def _setup_workspace(self, src_dir: Path, ws_name="trial", project="demo", grant=True):
        store.init(src_dir, ws_name, policy_for())
        app = Librarian(ws_name)
        app.scan(True)
        app.project_root(".", project)
        grant_info = None
        if grant:
            grant_info = scope.grant_project(app.ws, project, "default", scope="read", reason="test")
        return app, grant_info

    def _run_cli(self, *args):
        env = dict(os.environ, LIBRARIAN_HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, "-B", "-m", "librarian", *args],
            cwd=ROOT, env=env, capture_output=True, text=True,
        )

    def test_missing_and_revoked_grant_denied_without_leaking_paths(self):
        src = self.tmp / "demo"
        src.mkdir()
        (src / "README.md").write_text("# Demo\n", encoding="utf-8")
        (src / "PRIVATE_NAME_TOKEN.md").write_text("secret\n", encoding="utf-8")
        app, _ = self._setup_workspace(src, grant=False)

        with self.assertRaises(Error) as ctx:
            app.layout("demo", dry_run=True)
        self.assertEqual(ctx.exception.code, "DENIED")
        self.assertNotIn("PRIVATE_NAME_TOKEN", str(ctx.exception))

        res = self._run_cli("layout", "--workspace", "trial", "--project", "demo",
                            "--profile", "github", "--dry-run", "--json")
        self.assertNotEqual(res.returncode, 0)
        self.assertNotIn("PRIVATE_NAME_TOKEN", res.stdout + res.stderr)

        ginfo = scope.grant_project(app.ws, "demo", "default", scope="read", reason="temp")
        ok = app.layout("demo", dry_run=True)
        self.assertTrue(Path(ok["output_dir"]).is_dir())

        scope.revoke_project_grant(app.ws, ginfo["grant_id"], reason="revoked")
        with self.assertRaises(Error) as rctx:
            app.layout("demo", dry_run=True)
        self.assertEqual(rctx.exception.code, "DENIED")

    def test_stale_scan_refused(self):
        src = self.tmp / "stale"
        src.mkdir()
        (src / "README.md").write_text("# Stale\n", encoding="utf-8")
        app, _ = self._setup_workspace(src)
        (src / "new_file.md").write_text("added after scan\n", encoding="utf-8")
        with self.assertRaises(Error) as ctx:
            app.layout("demo", dry_run=True)
        self.assertEqual(ctx.exception.code, "STALE")

    def test_synthetic_fixture_outputs_determinism_and_no_source_writes(self):
        copy = self.tmp / "demo space café"
        files = {         '.gitignore': '__pycache__/\nnode_modules/\n',
          'LICENSE': 'MIT License\n\nCopyright (c) 2026 Synthetic Demo\n',
          'README.md': '# Synthetic Layout Demo\n'
                       '\n'
                       'A synthetic multi-language fixture for Nexus Librarian layout '
                       'preview tests.\n'
                       '\n'
                       '![Architecture Diagram](docs-v2/diagram.svg)\n'
                       '\n'
                       '## Getting Started\n'
                       '\n'
                       'Run `./run.sh` or read the [v2 '
                       'Guide](docs-v2/guide.md#overview).\n'
                       'Historical notes live in [v1 Notes](docs-v1/notes.md).\n'
                       'Jump back to [Getting Started](#getting-started).\n'
                       'Ambiguous link example: [Missing '
                       'Draft](docs-v1/missing-draft.md).\n',
          'docs-v1/legacy.md': '# Legacy Details\n\nInert synthetic v1 document.\n',
          'docs-v1/notes.md': '# Docs v1 Notes\n'
                              '\n'
                              'Superseded by [v2 Guide](../docs-v2/guide.md#overview).\n'
                              'See also [Legacy Details](./legacy.md).\n',
          'docs-v2/diagram.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="120" '
                                 'height="40"><rect width="120" height="40" '
                                 'fill="#e5e7eb"/><text x="10" y="25" font-size="12" '
                                 'fill="#111827">Demo</text></svg>\n',
          'docs-v2/guide.md': '# Docs v2 Guide\n'
                              '\n'
                              '## Overview\n'
                              '\n'
                              'Current synthetic guide.\n'
                              '\n'
                              '![Diagram](diagram.svg)\n',
          'package-lock.json': '{\n'
                               '  "name": "synthetic-layout-demo",\n'
                               '  "lockfileVersion": 3,\n'
                               '  "requires": true,\n'
                               '  "packages": {}\n'
                               '}\n',
          'package.json': '{\n'
                          '  "name": "synthetic-layout-demo",\n'
                          '  "private": true,\n'
                          '  "version": "0.1.0",\n'
                          '  "scripts": {"start": "./run.sh"}\n'
                          '}\n',
          'pyproject.toml': '[project]\n'
                            'name = "synthetic-layout-demo"\n'
                            'version = "0.1.0"\n'
                            'requires-python = ">=3.12"\n',
          'run.sh': '#!/bin/sh\nset -eu\nexec python3.12 ./src/app.py "$@"\n',
          'src/__init__.py': '',
          'src/app.py': 'import importlib\n'
                        'from .utils import greet\n'
                        '\n'
                        'def load_plugin(plugin_name: str):\n'
                        '    # Deliberately dynamic import for review detection.\n'
                        '    return importlib.import_module(f"plugins.{plugin_name}")\n'
                        '\n'
                        'if __name__ == "__main__":\n'
                        '    print(greet("demo"))\n',
          'src/helper.ts': 'export function formatLabel(label: string): string {\n'
                           '  return label.trim();\n'
                           '}\n',
          'src/index.ts': 'import { formatLabel } from "./helper";\n'
                          '\n'
                          'export async function loadDynamic(modName: string) {\n'
                          '  // Deliberately dynamic import for review detection.\n'
                          '  return import("./" + modName);\n'
                          '}\n'
                          '\n'
                          'export const title = formatLabel("demo");\n',
          'src/utils.py': 'def greet(name: str) -> str:\n    return f"hello {name}"\n',
          'tests/test_app.py': 'import unittest\n'
                               'from src.utils import greet\n'
                               '\n'
                               'class TestApp(unittest.TestCase):\n'
                               '    def test_greet(self):\n'
                               '        self.assertEqual(greet("x"), "hello x")\n',
          'tsconfig.json': '{\n'
                           '  "compilerOptions": {"target": "ES2022", "module": '
                           '"ESNext", "strict": true},\n'
                           '  "include": ["src/**/*.ts"]\n'
                           '}\n'}
        for name, text in files.items():
            dst = copy / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(text)
            if name.endswith(".sh"):
                dst.chmod(0o755)
        before = _snapshot(copy)

        app, _ = self._setup_workspace(copy)
        res1 = self._run_cli("layout", "--workspace", "trial", "--project", "demo",
                             "--profile", "github", "--dry-run", "--json")
        self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)
        env1 = json.loads(res1.stdout)
        self.assertEqual(env1["status"], "ok")
        data1 = env1["data"]

        out_dir = Path(data1["output_dir"])
        for fname in ("README.md", "tree-before.txt", "tree-after.txt",
                      "moves.tsv", "rows.json", "references.json", "manifest.json"):
            self.assertTrue((out_dir / fname).is_file(), fname)

        # Deterministic rerun produces identical plan_digest and rows.json
        res2 = self._run_cli("layout", "--workspace", "trial", "--project", "demo",
                             "--profile", "github", "--dry-run", "--json")
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
        data2 = json.loads(res2.stdout)["data"]
        self.assertEqual(data1["plan_digest"], data2["plan_digest"])
        self.assertEqual(data1["output_dir"], data2["output_dir"])

        # Source tree untouched (bytes + modes)
        self.assertEqual(before, _snapshot(copy))

        # No em dashes in suggested README
        readme = (out_dir / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("—", readme)

        # Check rows.json schema contract
        rows = json.loads((out_dir / "rows.json").read_text(encoding="utf-8"))
        self.assertTrue(len(rows) > 0)
        for row in rows:
            for k in ("old", "new", "decision", "reason", "blockers"):
                self.assertIn(k, row)
            self.assertIn(row["decision"], {"keep", "propose", "review", "excluded"})
            self.assertIsInstance(row["blockers"], list)
            if row["decision"] in ("keep", "excluded"):
                self.assertEqual(row["old"], row["new"])

    def test_clean_root_produces_zero_moves(self):
        copy = self.tmp / "clean"
        files = {         'LICENSE': 'MIT License\n',
          'README.md': '# Synthetic Clean Root\n\nSee [docs](docs/index.md).\n',
          'docs/index.md': '# Docs\n\nAlready clean.\n',
          'src/main.py': 'def main() -> int:\n    return 0\n'}
        for name, text in files.items():
            dst = copy / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(text)
            if name.endswith(".sh"):
                dst.chmod(0o755)
        app, _ = self._setup_workspace(copy)
        data = app.layout("demo", dry_run=True)
        rows = json.loads(Path(data["rows_path"]).read_text(encoding="utf-8"))
        moved = [r for r in rows if r["old"] != r["new"]]
        self.assertEqual(moved, [])

    def test_organize_still_restricted_to_inbox(self):
        src = self.tmp / "org"
        src.mkdir()
        (src / "README.md").write_text("# Org\n", encoding="utf-8")
        app, _ = self._setup_workspace(src)
        with self.assertRaises(Error) as ctx:
            app.organize(".")
        self.assertEqual(ctx.exception.code, "DENIED")

    def test_no_apply_option_on_layout(self):
        res = self._run_cli("layout", "--workspace", "trial", "--project", "demo",
                            "--profile", "github", "--apply")
        self.assertNotEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
