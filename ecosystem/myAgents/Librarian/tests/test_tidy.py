import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from librarian import tidy


def make(root: Path, files: dict):
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def snapshot(root: Path):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class Tidy(unittest.TestCase):
    def run_tidy(self, files, *extra):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        source, dest = Path(temp.name).resolve() / "thing", Path(temp.name).resolve() / "out"
        source.mkdir()
        make(source, files)
        before = snapshot(source)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(tidy.main([str(source), "--out", str(dest), *extra]), 0)
        self.assertEqual(snapshot(source), before, "the original changed")
        return dest

    def test_project_documents_move_and_references_follow(self):
        dest = self.run_tidy({
            "README.md": "# Thing\n\nDoes things. See [notes](NOTES.md) and NOTES.md.\n",
            "NOTES.md": "# Notes\n\nBack to [readme](README.md).\n\n## Next steps\n\n- ship it\n",
            "pack.py": 'FILES = ["NOTES.md"]\n',
        })
        self.assertTrue((dest / "docs/NOTES.md").is_file())
        self.assertIn("[notes](docs/NOTES.md) and docs/NOTES.md", (dest / "README.md").read_text())
        self.assertIn("(../README.md)", (dest / "docs/NOTES.md").read_text())
        self.assertIn('"docs/NOTES.md"', (dest / "scripts/pack.py").read_text())
        self.assertIn("ship it", (dest / "START_HERE.md").read_text())

    def test_sibling_folders_group_and_paths_follow(self):
        dest = self.run_tidy({
            "README.md": "# Thing\n\nSee [board](board-new/README.md).\n", "pyproject.toml": "",
            "board/main.c": '#include "../shared/a.h"\n', "board-new/README.md": "# Board\n",
            "board-new/main/build.cmake": "set(S ${CMAKE_CURRENT_LIST_DIR}/../../shared)\n",
            "shared/a.h": "x\n",
            "go.sh": 'cd "$(dirname "$0")"\ncat board-new/README.md\n',
        })
        self.assertIn('"../../shared/a.h"', (dest / "board/base/main.c").read_text())
        self.assertIn("/../../../shared", (dest / "board/new/main/build.cmake").read_text())
        self.assertIn("(board/new/README.md)", (dest / "README.md").read_text())
        script = (dest / "scripts/go.sh").read_text()
        self.assertIn('$(dirname "$0")/..', script)
        self.assertIn("cat board/new/README.md", script)
        self.assertNotIn("board-new/", (dest / "START_HERE.md").read_text())

    def test_name_used_unsafely_keeps_the_file_in_place(self):
        dest = self.run_tidy({
            "README.md": "# Thing\n", "pyproject.toml": "", "NOTES.md": "# Notes\n",
            "src/read.py": 'open(os.path.join(HERE, "..", "NOTES.md"))\n',
        })
        self.assertTrue((dest / "NOTES.md").is_file())

    def test_used_generated_file_returns_and_private_files_stay_out(self):
        dest = self.run_tidy({
            "README.md": "# Thing\n", "pyproject.toml": "",
            "check.py": 'open("output/mockup-screen.txt"); open("credentials.json")\n',
            "output/mockup-screen.txt": "picture", "output/unused.txt": "x",
            "credentials.json": "{}", "node_modules/a/index.js": "x", "old.py.bak": "x",
        })
        self.assertTrue((dest / "output/mockup-screen.txt").is_file())
        for name in ("output/unused.txt", "credentials.json", "node_modules", "old.py.bak"):
            self.assertFalse((dest / name).exists(), name)
        self.assertIn("credentials.json", (dest / "LIBRARIAN/REPORT.md").read_text())

    def test_loose_folder_is_filed_by_kind_and_family(self):
        dest = self.run_tidy({
            "Capstone Final Paper Section 1.docx": "a", "Capstone Final Paper Section 2.docx": "b",
            "photo.png": "c", "numbers.csv": "d", "thing.xyz": "e",
        })
        for name in ("documents/capstone-paper/Capstone Final Paper Section 1.docx", "images/photo.png",
                     "data/numbers.csv", "other/thing.xyz", "START_HERE.md", "LIBRARIAN/INDEX.md"):
            self.assertTrue((dest / name).exists(), name)

    def test_destination_is_never_overwritten_or_nested(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with self.assertRaises(SystemExit):
                tidy.destination(root, str(root / "inside"))
            with self.assertRaises(SystemExit):
                tidy.destination(root, temp)


if __name__ == "__main__":
    unittest.main()
