from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import json
import unittest

from fix_witness import DEMO, check
from fix_witness.__main__ import main


class FileEvidence(unittest.TestCase):
    def pair(self, old):
        root = Path(__file__).resolve().parents[1] / "examples"
        with redirect_stdout(StringIO()) as buf:
            code = main(["pair", str(root / "plan.json"), str(root / old), str(root / "after.xml")])
        return code, json.loads(buf.getvalue())

    def test_before_after(self):
        code, r = self.pair("before.xml")
        self.assertEqual(code, 0)
        self.assertEqual(r["transitions"][0]["before"], ["failure"])
        self.assertEqual(r["transitions"][0]["after"], ["passed"])

    def test_false_evidence(self):
        code, r = self.pair("after.xml")
        self.assertEqual(code, 1)
        self.assertEqual(r["findings"][0]["kind"], "previously_green")

    def test_status_only_skipped(self):
        data = deepcopy(DEMO)
        data["after"]["xml"] = data["after"]["xml"].replace('name="test_fix"', 'name="test_fix" status="notrun"')
        self.assertFalse(check(data)["ok"])

    def test_new_failure(self):
        data = deepcopy(DEMO)
        data["after"]["xml"] = data["after"]["xml"].replace(
            "</testsuite>", '<testcase name="extra"><error/></testcase></testsuite>')
        self.assertEqual(check(data)["findings"][0]["kind"], "new_failure")

    def test_whitespace_is_not_a_failure_signature(self):
        data = deepcopy(DEMO)
        data["expected"][0]["failure_contains"] = "  "
        with self.assertRaises(ValueError):
            check(data)
