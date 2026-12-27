"""L1: contracts and brief rules. Standard library only; runs under unittest or pytest."""
import copy, json, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
from mark3lib import schemas  # noqa: E402

FIX = HERE / "fixtures" / "mark3"


def load(name):
    return json.loads((FIX / name).read_text())


def brief(**over):
    b = load("brief-valid.json")
    b.update(over)
    return b


class Valid(unittest.TestCase):
    def test_each_valid_fixture(self):
        for kind in ("brief", "result", "scoutmap", "plan", "receipt"):
            self.assertEqual(schemas.validate(kind, load(f"{kind}-valid.json")), [], kind)

    def test_unknown_field_refused(self):
        b = brief(extra=1)
        self.assertTrue(any("extra" in p for p in schemas.validate("brief", b)))

    def test_missing_field_refused(self):
        b = brief()
        del b["DO"]
        self.assertTrue(any("DO" in p for p in schemas.validate("brief", b)))

    def test_wrong_schema_tag(self):
        self.assertTrue(schemas.validate("brief", brief(schema="mark3.brief/2")))


class BriefRules(unittest.TestCase):
    def problems(self, **over):
        return schemas.validate("brief", brief(**over))

    def test_rule1_write_subset_of_read(self):
        p = self.problems(FILES={"read": ["a.py"], "write": ["b.py"]})
        self.assertTrue(any("rule 1" in x for x in p))

    def test_rule1_write_matches_do_not_touch(self):
        p = self.problems(FILES={"read": ["acceptance/x.py"], "write": ["acceptance/x.py"]})
        self.assertTrue(any("rule 1" in x for x in p))

    def test_rule1_double_star_spans_folders(self):
        p = self.problems(FILES={"read": ["acceptance/t/deep/x.py"], "write": ["acceptance/t/deep/x.py"]})
        self.assertTrue(any("rule 1" in x for x in p))

    def test_rule2_done_when_only_checks(self):
        p = self.problems(DONE_WHEN=["it works"])
        self.assertTrue(any("rule 2" in x for x in p))

    def test_rule2_empty_done_when(self):
        self.assertTrue(any("rule 2" in x for x in self.problems(DONE_WHEN=[])))

    def test_rule3_do_length(self):
        p = self.problems(DO=" ".join(["word"] * 121))
        self.assertTrue(any("rule 3" in x for x in p))

    def test_rule3_do_one_paragraph(self):
        p = self.problems(DO="one\n\ntwo")
        self.assertTrue(any("rule 3" in x for x in p))

    def test_rule4_budget_cap(self):
        b = load("brief-valid.json")
        b["budget"]["tokens"] = 120001
        self.assertTrue(any("rule 4" in x for x in schemas.validate("brief", b)))
        b["size"] = "LARGE"
        self.assertEqual([x for x in schemas.validate("brief", b) if "rule 4" in x], [])

    def test_rule7_scout_and_reviewer_read_only(self):
        for role in ("scout", "reviewer"):
            p = self.problems(role=role)
            self.assertTrue(any("rule 7" in x for x in p), role)

    def test_fail_control_acceptance_write(self):
        p = self.problems(FILES={"read": ["acceptance/x.py"], "write": ["acceptance/x.py"]})
        self.assertTrue(p)


class PlanRules(unittest.TestCase):
    def two(self, needs_a=(), needs_b=()):
        a, b = brief(brief_id="t.a", needs=list(needs_a)), brief(brief_id="t.b", needs=list(needs_b))
        return [a, b]

    def test_rule5_overlap_needs_each_other(self):
        self.assertTrue(any("rule 5" in x for x in schemas.validate_plan(self.two())))
        self.assertEqual(schemas.validate_plan(self.two(needs_b=["t.a"])), [])
        self.assertEqual(schemas.validate_plan(self.two(needs_a=["t.b"])), [])

    def test_rule6_cycle(self):
        p = schemas.validate_plan(self.two(["t.b"], ["t.a"]))
        self.assertTrue(any("rule 6" in x for x in p))

    def test_needs_unknown(self):
        p = schemas.validate_plan(self.two(needs_b=["t.zzz"]))
        self.assertTrue(any("rule 6" in x for x in p))


class ResultReceipt(unittest.TestCase):
    def test_result_status_enum(self):
        r = load("result-valid.json")
        r["status"] = "ok"
        self.assertTrue(schemas.validate("result", r))

    def test_claim_needs_proof(self):
        r = load("result-valid.json")
        r["claims"][0]["proof"] = " "
        self.assertTrue(schemas.validate("result", r))

    def test_receipt_null_tokens_allowed_zero_never_added(self):
        r = load("receipt-valid.json")
        r["cache_read"] = None
        self.assertEqual(schemas.validate("receipt", r), [])
        self.assertIsNone(schemas.normalize_receipt(r)["cache_read"])
        self.assertEqual(schemas.normalize_receipt(r)["cache_read"], None)
        self.assertNotEqual(schemas.normalize_receipt(r)["cache_read"], 0)

    def test_receipt_tokens_must_be_int_or_null(self):
        r = load("receipt-valid.json")
        r["output"] = "12"
        self.assertTrue(schemas.validate("receipt", r))

    def test_model_observed_null_not_alias(self):
        r = load("receipt-valid.json")
        r["model_observed"] = None
        self.assertEqual(schemas.validate("receipt", r), [])


if __name__ == "__main__":
    unittest.main()
