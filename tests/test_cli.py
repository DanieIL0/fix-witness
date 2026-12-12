import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from fix_witness.__main__ import main


class CommandTests(unittest.TestCase):
    def run_command(self, args):
        out = StringIO()
        with redirect_stdout(out):
            status = main(args)
        return status, json.loads(out.getvalue())

    def test_case(self):
        case = Path(__file__).resolve().parents[1] / "examples" / "case.json"
        code, report = self.run_command(["check", str(case)])
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertTrue(report["findings"])

    def test_example_and_demo(self):
        self.assertEqual(self.run_command(["example"])[0], 0)
        self.assertEqual(self.run_command(["demo"])[0], 0)

    def test_duplicate_json_field(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.json"
            path.write_text('{"x":1,"x":2}', encoding="utf-8")
            code, report = self.run_command(["check", str(path)])
            self.assertEqual(code, 2)
            self.assertIn("duplicate property", report["error"])
