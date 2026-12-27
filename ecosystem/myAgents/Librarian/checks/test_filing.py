"""Unit tests for components.filing.plan."""

import unittest

from components.filing import plan


def _row(path: str, digest_char: str = "a", size: int = 10, **extra) -> dict:
    return dict(path=path, sha256=digest_char * 64, size=size, **extra)


class TestFiling(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(plan([]), [])

    def test_retains_fields_without_mutating_input(self):
        src = [_row("notes/readme.md", "1", size=42, custom="keep")]
        snapshot = [dict(src[0])]
        result = plan(src)
        self.assertEqual(src, snapshot)
        self.assertEqual(len(result), 1)
        out = result[0]
        self.assertEqual(out["path"], "notes/readme.md")
        self.assertEqual(out["sha256"], "1" * 64)
        self.assertEqual(out["size"], 42)
        self.assertEqual(out["custom"], "keep")
        for key in ("target", "category", "duplicate_of", "version_group", "version", "recommended"):
            self.assertIn(key, out)
        self.assertIsNone(out["duplicate_of"])
        self.assertIsNone(out["version_group"])
        self.assertIsNone(out["version"])
        self.assertTrue(out["recommended"])

    def test_categories_and_directory_structure(self):
        rows = [
            _row("sub/a.md", "1"),
            _row("src/app.py", "2"),
            _row("cfg/data.json", "3"),
            _row("img/pic.png", "4"),
            _row("arc/bundle.tar.gz", "5"),
            _row("Makefile", "6"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertEqual(by_path["sub/a.md"]["category"], "docs")
        self.assertEqual(by_path["sub/a.md"]["target"], "docs/sub/a.md")
        self.assertEqual(by_path["src/app.py"]["category"], "code")
        self.assertEqual(by_path["src/app.py"]["target"], "code/src/app.py")
        self.assertEqual(by_path["cfg/data.json"]["category"], "data")
        self.assertEqual(by_path["cfg/data.json"]["target"], "data/cfg/data.json")
        self.assertEqual(by_path["img/pic.png"]["category"], "media")
        self.assertEqual(by_path["img/pic.png"]["target"], "media/img/pic.png")
        self.assertEqual(by_path["arc/bundle.tar.gz"]["category"], "archives")
        self.assertEqual(by_path["arc/bundle.tar.gz"]["target"], "archives/arc/bundle.tar.gz")
        self.assertEqual(by_path["Makefile"]["category"], "other")
        self.assertEqual(by_path["Makefile"]["target"], "other/Makefile")

    def test_numeric_version_grouping_and_siblings_only(self):
        rows = [
            _row("Note-v1.9.md", "1"),
            _row("Note-v1.10.md", "2"),
            _row("Note-v1.2.md", "3"),
            _row("other/Note-v1.99.md", "4"),
        ]
        result = plan(rows)
        by_path = {r["path"]: r for r in result}
        self.assertEqual(by_path["Note-v1.9.md"]["version_group"], by_path["Note-v1.10.md"]["version_group"])
        self.assertEqual(by_path["Note-v1.2.md"]["version_group"], by_path["Note-v1.10.md"]["version_group"])
        self.assertNotEqual(by_path["other/Note-v1.99.md"]["version_group"], by_path["Note-v1.10.md"]["version_group"])
        self.assertEqual(by_path["Note-v1.10.md"]["version"], "1.10")
        self.assertTrue(by_path["Note-v1.10.md"]["recommended"])
        self.assertFalse(by_path["Note-v1.9.md"]["recommended"])
        self.assertFalse(by_path["Note-v1.2.md"]["recommended"])
        self.assertTrue(by_path["other/Note-v1.99.md"]["recommended"])

    def test_dotted_and_compound_versions(self):
        rows = [
            _row("report-1.9.txt", "1"),
            _row("report-1.10.txt", "2"),
            _row("backup-v1.9.tar.gz", "3"),
            _row("backup-v1.10.tar.gz", "4"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertTrue(by_path["report-1.10.txt"]["recommended"])
        self.assertFalse(by_path["report-1.9.txt"]["recommended"])
        self.assertEqual(by_path["backup-v1.9.tar.gz"]["version_group"], by_path["backup-v1.10.tar.gz"]["version_group"])
        self.assertTrue(by_path["backup-v1.10.tar.gz"]["recommended"])
        self.assertFalse(by_path["backup-v1.9.tar.gz"]["recommended"])

    def test_prerelease_not_latest_stable(self):
        rows = [
            _row("Note-v1.9.md", "1"),
            _row("Note-v1.10.md", "2"),
            _row("Note-v2.0-rc1.md", "3"),
            _row("Note-v2.0-alpha.1.md", "4"),
            _row("Note-v2.0-beta.2.md", "5"),
            _row("Note-v2.0a1.md", "6"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertEqual([p for p, r in by_path.items() if r["recommended"]], ["Note-v1.10.md"])

    def test_only_prereleases_recommends_none(self):
        rows = [
            _row("Spec-v1.0-alpha.1.md", "1"),
            _row("Spec-v1.0-beta.1.md", "2"),
        ]
        result = plan(rows)
        self.assertEqual([r for r in result if r["recommended"]], [])

    def test_build_metadata_is_stable(self):
        rows = [
            _row("Note-v1.9.0.md", "1"),
            _row("Note-v1.10.0+build.5.md", "2"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertTrue(by_path["Note-v1.10.0+build.5.md"]["recommended"])

    def test_exact_duplicates_by_hash(self):
        rows = [
            _row("archive/copy.txt", "a"),
            _row("copy.txt", "A"),
            _row("unique.txt", "b"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertIsNone(by_path["copy.txt"]["duplicate_of"])
        self.assertTrue(by_path["copy.txt"]["recommended"])
        self.assertEqual(by_path["archive/copy.txt"]["duplicate_of"], "copy.txt")
        self.assertFalse(by_path["archive/copy.txt"]["recommended"])
        self.assertIsNone(by_path["unique.txt"]["duplicate_of"])
        self.assertTrue(by_path["unique.txt"]["recommended"])

    def test_duplicate_prefers_stable_over_prerelease_canonical(self):
        rows = [
            _row("app-v1.0-rc1.md", "c"),
            _row("app-v1.0.md", "c"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertIsNone(by_path["app-v1.0.md"]["duplicate_of"])
        self.assertTrue(by_path["app-v1.0.md"]["recommended"])
        self.assertEqual(by_path["app-v1.0-rc1.md"]["duplicate_of"], "app-v1.0.md")
        self.assertFalse(by_path["app-v1.0-rc1.md"]["recommended"])

    def test_duplicate_copy_does_not_suppress_latest_stable(self):
        for copy_path in ("copy.md", "A-copy.md"):
            with self.subTest(copy_path=copy_path):
                rows = [
                    _row("Note-v1.0.md", "a"),
                    _row("Note-v2.0.md", "b"),
                    _row(copy_path, "b"),
                ]
                by_path = {r["path"]: r for r in plan(rows)}
                self.assertIsNone(by_path["Note-v2.0.md"]["duplicate_of"])
                self.assertTrue(by_path["Note-v2.0.md"]["recommended"])
                self.assertEqual(by_path[copy_path]["duplicate_of"], "Note-v2.0.md")
                self.assertFalse(by_path[copy_path]["recommended"])
                self.assertIsNone(by_path["Note-v1.0.md"]["duplicate_of"])
                self.assertFalse(by_path["Note-v1.0.md"]["recommended"])

        # Nested latest stable version beats shallower unversioned duplicate.
        rows = [
            _row("sub/Note-v1.0.md", "a"),
            _row("sub/Note-v2.0.md", "b"),
            _row("copy.md", "b"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertIsNone(by_path["sub/Note-v2.0.md"]["duplicate_of"])
        self.assertTrue(by_path["sub/Note-v2.0.md"]["recommended"])
        self.assertEqual(by_path["copy.md"]["duplicate_of"], "sub/Note-v2.0.md")
        self.assertFalse(by_path["copy.md"]["recommended"])
        self.assertFalse(by_path["sub/Note-v1.0.md"]["recommended"])

        # Duplicate with another version group's latest stable never falls back to older version.
        rows = [
            _row("Note-v1.0.md", "a"),
            _row("Note-v2.0.md", "b"),
            _row("A-v1.0.md", "b"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertIsNone(by_path["A-v1.0.md"]["duplicate_of"])
        self.assertTrue(by_path["A-v1.0.md"]["recommended"])
        self.assertEqual(by_path["Note-v2.0.md"]["duplicate_of"], "A-v1.0.md")
        self.assertFalse(by_path["Note-v2.0.md"]["recommended"])
        self.assertFalse(by_path["Note-v1.0.md"]["recommended"])

        # Identical content across two versions keeps the newer version canonical and recommended.
        rows = [
            _row("Note-v1.0.md", "a"),
            _row("Note-v2.0.md", "a"),
        ]
        by_path = {r["path"]: r for r in plan(rows)}
        self.assertIsNone(by_path["Note-v2.0.md"]["duplicate_of"])
        self.assertTrue(by_path["Note-v2.0.md"]["recommended"])
        self.assertEqual(by_path["Note-v1.0.md"]["duplicate_of"], "Note-v2.0.md")
        self.assertFalse(by_path["Note-v1.0.md"]["recommended"])

    def test_case_insensitive_collisions_preserved(self):
        rows = [
            _row("README.md", "1"),
            _row("readme.md", "2"),
            _row("Readme.md", "3"),
            _row("README__2.md", "4"),
        ]
        result = plan(rows)
        self.assertEqual(len(result), 4)
        lower_targets = [r["target"].lower() for r in result]
        self.assertEqual(len(lower_targets), len(set(lower_targets)))
        by_path = {r["path"]: r for r in result}
        self.assertEqual(by_path["README.md"]["target"], "docs/README.md")
        self.assertEqual(by_path["README__2.md"]["target"], "docs/README__2.md")
        for r in result:
            self.assertTrue(r["target"].lower().endswith(".md"))

    def test_case_insensitive_file_directory_prefix_collisions(self):
        rows = [
            _row("README", "1"),
            _row("readme/example", "2"),
            _row("README__2", "3"),
            _row("readme__3/nested", "4"),
            _row("dir.txt", "5"),
            _row("DIR.TXT/notes.md", "6"),
            _row("chain", "7"),
            _row("CHAIN/mid", "8"),
            _row("chain/mid/leaf", "9"),
        ]
        result = plan(rows)
        self.assertEqual(len(result), len(rows))
        files_lower = [r["target"].lower() for r in result]
        self.assertEqual(len(files_lower), len(set(files_lower)))
        dirs_lower = set()
        for target in files_lower:
            parts = target.split("/")
            for i in range(1, len(parts)):
                dirs_lower.add("/".join(parts[:i]))
        self.assertTrue(set(files_lower).isdisjoint(dirs_lower))

        by_path = {r["path"]: r for r in result}
        self.assertEqual(by_path["readme/example"]["target"], "other/readme/example")
        self.assertEqual(by_path["README__2"]["target"], "other/README__2")
        self.assertEqual(by_path["README"]["target"], "other/README__4")
        self.assertEqual(by_path["DIR.TXT/notes.md"]["target"], "docs/DIR.TXT/notes.md")
        self.assertEqual(by_path["dir.txt"]["target"], "docs/dir__2.txt")
        self.assertEqual(by_path["chain/mid/leaf"]["target"], "other/chain/mid/leaf")

    def test_deterministic_sorting(self):
        rows = [
            _row("b/Note-v1.10.md", "1"),
            _row("a/README.md", "2"),
            _row("a/readme.md", "3"),
            _row("b/Note-v1.9.md", "4"),
            _row("code/x.py", "5"),
        ]
        self.assertEqual(plan(rows), plan(list(reversed(rows))))

    def test_invalid_paths_rejected(self):
        bad_paths = [
            "",
            "/abs/file.txt",
            "../evil",
            "a/../b.txt",
            "..",
            ".",
            "./a.txt",
            "a/./b.txt",
            "a\\b.txt",
            "C:\\windows\\file.txt",
            "C:/windows/file.txt",
            "a//b.txt",
            "dir/",
            "bad\x00name.txt",
        ]
        for bad in bad_paths:
            with self.subTest(path=bad):
                with self.assertRaises(ValueError):
                    plan([_row(bad)])

    def test_invalid_metadata_rejected(self):
        bad_rows = [
            "not-a-dict",
            dict(sha256="a" * 64, size=1),
            dict(path="a.txt", size=1),
            dict(path="a.txt", sha256="a" * 64),
            dict(path="a.txt", sha256="", size=1),
            dict(path="a.txt", sha256="not-hex", size=1),
            dict(path="a.txt", sha256="a" * 64, size=-1),
            dict(path="a.txt", sha256="a" * 64, size=True),
            dict(path="a.txt", sha256="a" * 64, size="1"),
            dict(path=123, sha256="a" * 64, size=1),
        ]
        for bad in bad_rows:
            with self.subTest(row=bad):
                with self.assertRaises(ValueError):
                    plan([bad])


if __name__ == "__main__":
    unittest.main()

class VersionBoundaries(unittest.TestCase):
    def test_distinct_parent_directories(self):
        rows = plan([_row("A/Notes-v1.md","e"),_row("a/Notes-v2.md","f")])
        self.assertTrue(all(row["recommended"] for row in rows))

    def test_short_digest_refused(self):
        with self.assertRaises(ValueError):
            plan([dict(path="doc.md", sha256="a", size=2)])
