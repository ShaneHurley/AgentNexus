"""Comprehensive tests for G09: Automatic repository and scope discovery."""
import json
from pathlib import Path
import pytest

from mark2.discovery import discover_scope, tokenize_request
from mark2 import bootstrap


def test_tokenize_request():
    """Verify substantive token extraction and stop-word filtering."""
    tokens = tokenize_request("Fix the parser so it handles empty input correctly and update the relevant tests")
    assert "parser" in tokens
    assert "empty" in tokens
    assert "input" in tokens
    assert "tests" in tokens
    assert "the" not in tokens
    assert "and" not in tokens
    assert "fix" not in tokens


def test_simple_python_project(tmp_path):
    """Test discovery on a simple 1-module, 1-test project."""
    root = tmp_path / "simple_proj"
    root.mkdir()
    bootstrap.setup(root)

    (root / "calculator.py").write_text("class Calculator:\n    def add(self, a, b):\n        return a + b\n")
    (root / "test_calculator.py").write_text("from calculator import Calculator\ndef test_add():\n    assert Calculator().add(1, 2) == 3\n")
    (root / "unrelated.py").write_text("def banner(): print('hello')\n")

    res = discover_scope(root, "Update the calculator to support addition")
    assert "calculator.py" in res["files"]
    assert "test_calculator.py" in res["files"]
    assert "unrelated.py" not in res["files"]
    assert res["risk_class"] == "low"
    assert res["complexity_class"] in {"XS", "S"}
    assert len(res["justifications"]) >= 2


def test_multi_module_with_imports(tmp_path):
    """Test discovery resolving dependency graph where module A imports module B and test imports A."""
    root = tmp_path / "multi_proj"
    root.mkdir()
    bootstrap.setup(root)

    pkg = root / "mylib"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "core.py").write_text("def engine_run(): return 42\n")
    (pkg / "api.py").write_text("from mylib.core import engine_run\ndef serve(): return engine_run()\n")

    tests = root / "tests"
    tests.mkdir()
    (tests / "test_api.py").write_text("from mylib.api import serve\ndef test_serve(): assert serve() == 42\n")

    res = discover_scope(root, "Fix engine_run in the core engine")
    assert "mylib/core.py" in res["files"]
    # Companion test or importer should be discovered
    assert any("api.py" in f or "test_api.py" in f for f in res["files"])
    assert res["risk_class"] == "low"


def test_misleading_filenames(tmp_path):
    """Verify that actual symbol definitions rank higher than misleading filename/comments."""
    root = tmp_path / "misleading_proj"
    root.mkdir()
    bootstrap.setup(root)

    # Actual parser
    (root / "syntax.py").write_text("class Parser:\n    def parse(self, text): pass\n")
    # Misleading file that just has 'parser' in comment or variable
    (root / "parser_notes.txt").write_text("notes about the ancient parser in v1")
    (root / "logger.py").write_text("# This is not a parser\ndef log(): pass\n")

    res = discover_scope(root, "Fix the Parser class parse method")
    assert res["files"][0] == "syntax.py"
    just = res["justifications"][0]
    assert just["symbol"] == "Parser"
    assert "syntax.py" in res["files"]


def test_tests_in_another_directory(tmp_path):
    """Test discovery locating tests in tests/unit/ when source is in src/."""
    root = tmp_path / "nested_proj"
    root.mkdir()
    bootstrap.setup(root)

    src = root / "src/subsystem"
    src.mkdir(parents=True)
    (src / "parser.py").write_text("class Parser:\n    def parse(self, text):\n        return []\n")

    test_dir = root / "tests/unit"
    test_dir.mkdir(parents=True)
    (test_dir / "test_parser.py").write_text("from src.subsystem.parser import Parser\ndef test_parser(): assert Parser().parse('') == []\n")

    res = discover_scope(root, "Fix the parser so it handles empty input and update the unit tests")
    assert "src/subsystem/parser.py" in res["files"]
    assert "tests/unit/test_parser.py" in res["files"]


def test_restricted_and_high_risk_files(tmp_path):
    """Test automatic risk floor elevation and critical files reporting."""
    root = tmp_path / "risk_proj"
    root.mkdir()
    bootstrap.setup(root)

    (root / "auth.py").write_text("def authenticate_user(token):\n    return True\n")
    (root / "payments.py").write_text("def process_payment(amount):\n    return True\n")

    # 1. Security / Auth risk
    res_auth = discover_scope(root, "Update authenticate_user credentials handling")
    assert "auth.py" in res_auth["files"]
    assert res_auth["risk_class"] == "high"
    assert res_auth["requires_review"] is True
    assert any(cf["path"] == "auth.py" for cf in res_auth["critical_files"])

    # 2. Payment risk
    res_pay = discover_scope(root, "Update process_payment calculation logic")
    assert "payments.py" in res_pay["files"]
    assert res_pay["risk_class"] == "high"
    assert res_pay["requires_review"] is True
    assert any(cf["path"] == "payments.py" for cf in res_pay["critical_files"])


def test_large_repo_hits_discovery_bounds(tmp_path):
    """Test that discovery enforces max_files bound and does not crawl unbounded."""
    root = tmp_path / "large_proj"
    root.mkdir()
    bootstrap.setup(root)

    # Create 25 modules matching 'service'
    for i in range(25):
        (root / f"service_{i:02d}.py").write_text(f"class Service{i:02d}:\n    def run(self): pass\n")

    res = discover_scope(root, "Refactor the service classes", max_files=5)
    assert len(res["files"]) == 5
    assert res["omitted_candidates_count"] == 20
    assert res["bounded"] is True


def test_user_exclusions_strictly_respected(tmp_path):
    """Test that caller-specified exclusions are never included in proposed scope."""
    root = tmp_path / "exclude_proj"
    root.mkdir()
    bootstrap.setup(root)

    (root / "parser.py").write_text("class Parser: pass\n")
    (root / "test_parser.py").write_text("from parser import Parser\n")

    res = discover_scope(root, "Fix parser and tests", exclusions=["test_parser.py"])
    assert "parser.py" in res["files"]
    assert "test_parser.py" not in res["files"]


def test_discovery_never_authorizes_writes(tmp_path):
    """Verify that discover_scope is strictly read-only and emits an advisory proposal."""
    root = tmp_path / "readonly_proj"
    root.mkdir()
    bootstrap.setup(root)
    (root / "module.py").write_text("def sample(): pass\n")
    mtime_before = (root / "module.py").stat().st_mtime_ns

    proposal = discover_scope(root, "Update sample function in module.py")
    assert proposal["schema"] == "scope-proposal/v1"
    assert proposal["files"] == ["module.py"]
    # File content and mtime must be completely untouched
    assert (root / "module.py").stat().st_mtime_ns == mtime_before
