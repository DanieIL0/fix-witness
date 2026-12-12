import contextlib
import io
import json
import os
import tempfile
import unittest

from fix_witness import DEMO, check
from fix_witness.__main__ import main

HASH_A = "a" * 64
HASH_B = "b" * 64
ENV = "synthetic-env"


def _case(cls, name, kind="pass", msg="assert x", text="AssertionError assert x", flaky=False):
    if kind == "pass" and not flaky:
        return f'<testcase classname="{cls}" name="{name}"/>'
    inner = ""
    if kind == "fail":
        inner += f'<failure message="{msg}">{text}</failure>'
    elif kind == "error":
        inner += f'<error message="{msg}">{text}</error>'
    elif kind == "skip":
        inner += f'<skipped message="{msg}"/>'
    if flaky:
        inner += '<flakyFailure message="flaky"/>'
    return f'<testcase classname="{cls}" name="{name}">{inner}</testcase>'


def _suite(cases, nested=False, ns=False):
    body = "".join(cases)
    if ns:
        return f'<testsuites xmlns="urn:x"><testsuite name="s">{body}</testsuite></testsuites>'
    if nested:
        return f'<testsuites><testsuite name="o"><testsuite name="i">{body}</testsuite></testsuite></testsuites>'
    return f'<testsuite name="s">{body}</testsuite>'


def _data(bx, ax, exp, hb=HASH_A, ha=HASH_A, eb=ENV, ea=ENV):
    return {
        "before": {"test_sha256": hb, "environment": eb, "xml": bx},
        "after": {"test_sha256": ha, "environment": ea, "xml": ax},
        "expected": exp,
    }


def _kinds(res):
    return {f["kind"] for f in res["findings"]}


class TestCore(unittest.TestCase):
    def test_clean_red_green(self):
        b = _suite([_case("C", "t1", "fail"), _case("C", "t2")])
        a = _suite([_case("C", "t1"), _case("C", "t2")])
        d = _data(b, a, [{"id": "C::t1", "failure_contains": "assert x"}])
        r = check(d)
        self.assertTrue(r["ok"])
        self.assertEqual(r["findings"], [])

    def test_demo_clean(self):
        self.assertIsInstance(DEMO, dict)
        r = check(DEMO)
        self.assertTrue(r["ok"])
        self.assertEqual(r["findings"], [])

    def test_nested_and_namespace(self):
        b = _suite([_case("C", "t1", "fail")], nested=True)
        a = _suite([_case("C", "t1")], ns=True)
        d = _data(b, a, [{"id": "C::t1", "failure_contains": "assert"}])
        self.assertTrue(check(d)["ok"])

    def test_previously_green(self):
        b = _suite([_case("C", "t1")])
        a = _suite([_case("C", "t1")])
        r = check(_data(b, a, [{"id": "C::t1", "failure_contains": "assert"}]))
        self.assertFalse(r["ok"])
        self.assertIn("previously_green", _kinds(r))

    def test_failure_text_mismatch_and_after_failure(self):
        b = _suite([_case("C", "t1", "fail", msg="other", text="other")])
        a = _suite([_case("C", "t1", "fail")])
        r = check(_data(b, a, [{"id": "C::t1", "failure_contains": "assert x"}]))
        self.assertFalse(r["ok"])
        k = _kinds(r)
        self.assertIn("failure_text_mismatch", k)
        self.assertIn("after_failure", k)

    def test_hash_env_mismatch(self):
        b = _suite([_case("C", "t1", "fail")])
        a = _suite([_case("C", "t1")])
        e = [{"id": "C::t1", "failure_contains": "assert"}]
        r1 = check(_data(b, a, e, hb=HASH_A, ha=HASH_B))
        self.assertFalse(r1["ok"])
        self.assertIn("hash_mismatch", _kinds(r1))
        r2 = check(_data(b, a, e, eb="e1", ea="e2"))
        self.assertFalse(r2["ok"])
        self.assertIn("environment_mismatch", _kinds(r2))

    def test_error_skip(self):
        e = [{"id": "C::t1", "failure_contains": "assert"}]
        b = _suite([_case("C", "t1", "error")])
        a = _suite([_case("C", "t1")])
        self.assertIn("before_error", _kinds(check(_data(b, a, e))))
        b2 = _suite([_case("C", "t1", "fail")])
        a2 = _suite([_case("C", "t1", "skip")])
        r2 = check(_data(b2, a2, e))
        self.assertFalse(r2["ok"])
        self.assertIn("after_skipped", _kinds(r2))

    def test_duplicate_flaky_missing(self):
        e = [{"id": "C::t1", "failure_contains": "assert"}]
        b = _suite([_case("C", "t1", "fail"), _case("C", "t1", "fail")])
        a = _suite([_case("C", "t1")])
        self.assertIn("duplicate_id", _kinds(check(_data(b, a, e))))
        bf = _suite([_case("C", "t1", "fail", flaky=True)])
        self.assertIn("flaky_retry", _kinds(check(_data(bf, a, e))))
        bm = _suite([_case("C", "t9", "fail")])
        am = _suite([_case("C", "t9")])
        r = check(_data(bm, am, [{"id": "C::missing", "failure_contains": "x"}]))
        self.assertIn("missing_test", _kinds(r))

    def test_unrelated_regression_disappearing(self):
        b = _suite([_case("C", "t1", "fail"), _case("C", "u1"), _case("C", "u2")])
        a = _suite([_case("C", "t1"), _case("C", "u1", "fail")])
        r = check(_data(b, a, [{"id": "C::t1", "failure_contains": "assert"}]))
        self.assertFalse(r["ok"])
        k = _kinds(r)
        self.assertIn("unrelated_regression", k)
        self.assertIn("unrelated_missing", k)

    def test_malformed_dtd_entity(self):
        good = _suite([_case("C", "t1")])
        e = [{"id": "C::t1", "failure_contains": "x"}]
        with self.assertRaises(ValueError):
            check(_data("<testsuite><testcase>", good, e))
        dtd = '<!DOCTYPE x [<!ENTITY y "z">]><testsuite></testsuite>'
        with self.assertRaises(ValueError):
            check(_data(dtd, good, e))
        ent = _suite(['<testcase classname="C" name="t1"><failure>&custom;</failure></testcase>'])
        with self.assertRaises(ValueError):
            check(_data(ent, good, e))
        ok_ent = _suite([_case("C", "t1", "fail", msg="a &amp; b", text="a &amp; b")])
        r = check(_data(ok_ent, good, [{"id": "C::t1", "failure_contains": "a & b"}]))
        self.assertTrue(r["ok"])

    def test_invalid_data(self):
        good = _suite([_case("C", "t1", "fail")])
        good_a = _suite([_case("C", "t1")])
        e = [{"id": "C::t1", "failure_contains": "assert"}]
        with self.assertRaises(ValueError):
            check({})
        with self.assertRaises(ValueError):
            check(_data(good, good_a, e, hb="xyz"))
        with self.assertRaises(ValueError):
            check(_data(good, good_a, e, eb="  "))
        with self.assertRaises(ValueError):
            check(_data(good, good_a, []))
        with self.assertRaises(ValueError):
            check(_data(good, good_a, [{"id": "C::t1", "failure_contains": "a"},
                                       {"id": "C::t1", "failure_contains": "b"}]))
        with self.assertRaises(ValueError):
            check(_data(good, good_a, [{"id": "no-sep", "failure_contains": "x"}]))
        with self.assertRaises(ValueError):
            no_name = '<testsuite><testcase classname="C"/></testsuite>'
            check(_data(no_name, good_a, e))

    def test_cli(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["demo"]), 0)
        self.assertIn('"ok"', buf.getvalue())
        b = _suite([_case("C", "t1", "fail")])
        a = _suite([_case("C", "t1")])
        clean = _data(b, a, [{"id": "C::t1", "failure_contains": "assert"}])
        dirty = _data(a, a, [{"id": "C::t1", "failure_contains": "assert"}])
        for payload, code in ((clean, 0), (dirty, 1), ({"bad": 1}, 2)):
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
                json.dump(payload, fh)
                p = fh.name
            try:
                b2 = io.StringIO()
                with contextlib.redirect_stdout(b2):
                    self.assertEqual(main(["check", p]), code)
                self.assertIn('"ok"', b2.getvalue())
            finally:
                os.unlink(p)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["check", "no-such-file.json"]), 2)
            self.assertEqual(main([]), 2)


if __name__ == "__main__":
    unittest.main()
