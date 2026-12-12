"""Offline red-green audit of two saved JUnit reports.

Consistent-with evidence only; does not prove cause. No network, no execution.
"""

import re
import xml.etree.ElementTree as ET

_SHA = re.compile(r"^[0-9a-fA-F]{64}$")
_DTD = re.compile(r"<!\s*(DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)", re.IGNORECASE)


def _local(tag):
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag.split(":")[-1]


def _ctext(ch):
    typ = ch.get("type") or ""
    msg = ch.get("message") or ""
    txt = "".join(ch.itertext()) or ""
    return f"{typ} {msg} {txt}".strip()


def _flaky_attr(attrib):
    for k in attrib:
        lk = k.lower()
        if "flaky" in lk or "rerun" in lk or "retry" in lk:
            return True
    return False


def _parse(xml_str, label):
    if not isinstance(xml_str, str) or not xml_str.strip():
        raise ValueError(f"{label}.xml must be nonempty string")
    if _DTD.search(xml_str) or "\x00" in xml_str:
        raise ValueError(f"{label}.xml: DTD, custom entities and NUL are not supported")
    try:
        root = ET.fromstring(xml_str)
    except (ET.ParseError, LookupError, UnicodeError):
        raise ValueError(f"{label}.xml: malformed XML") from None
    if _local(root.tag) not in ("testsuite", "testsuites"):
        raise ValueError(f"{label}.xml: root must be testsuite/testsuites")
    out = {}
    suite_flaky = False
    for el in root.iter():
        tag0 = _local(el.tag)
        if tag0.lower() in ("testsuite", "testsuites") and _flaky_attr(el.attrib):
            suite_flaky = True
        if tag0 != "testcase":
            continue
        name = el.get("name")
        if not name or not name.strip():
            raise ValueError(f"{label}.xml: testcase missing name")
        tid = f"{el.get('classname') or ''}::{name}"
        flaky = _flaky_attr(el.attrib)
        for d in el.iter():
            if d is el:
                continue
            ln = _local(d.tag).lower()
            if "flaky" in ln or "rerun" in ln or "retry" in ln:
                flaky = True
            if _flaky_attr(d.attrib):
                flaky = True
            if ln == "property":
                for v in d.attrib.values():
                    vl = v.lower()
                    if "flaky" in vl or "rerun" in vl or "retry" in vl:
                        flaky = True
        fail_txt, err_txt = "", ""
        skipped, hf, he = False, False, False
        for ch in list(el):
            ln = _local(ch.tag).lower()
            if ln == "failure":
                hf = True
                t = _ctext(ch)
                fail_txt = t if not fail_txt else fail_txt + "\n" + t
            elif ln == "error":
                he = True
                t = _ctext(ch)
                err_txt = t if not err_txt else err_txt + "\n" + t
            elif ln in ("skipped", "skip"):
                skipped = True
        status_attr = (el.get("status") or "").strip().lower()
        if status_attr in ("notrun", "disabled", "skipped", "ignored"):
            skipped = True
        elif status_attr in ("failed", "failure", "error") and not hf:
            he = True
        if skipped:
            status = "skipped"
        elif he:
            status = "error"
        elif hf:
            status = "failure"
        else:
            status = "passed"
        out.setdefault(tid, []).append({
            "status": status, "failure_text": fail_txt,
            "error_text": err_txt, "flaky": flaky,
        })
    return out, suite_flaky


def check(data):
    if not isinstance(data, dict):
        raise ValueError("data must be dict")
    if "before" not in data or "after" not in data or "expected" not in data:
        raise ValueError("data needs before/after/expected")
    before, after, expected = data["before"], data["after"], data["expected"]
    for label, part in (("before", before), ("after", after)):
        if not isinstance(part, dict):
            raise ValueError(f"{label} must be dict")
        for k in ("test_sha256", "environment", "xml"):
            if k not in part:
                raise ValueError(f"{label} missing {k}")
        if not isinstance(part["test_sha256"], str) or not _SHA.fullmatch(part["test_sha256"]):
            raise ValueError(f"{label}.test_sha256 must be 64 hex chars")
        if not isinstance(part["environment"], str) or not part["environment"].strip():
            raise ValueError(f"{label}.environment must be nonempty string")
        if not isinstance(part["xml"], str) or not part["xml"].strip():
            raise ValueError(f"{label}.xml must be nonempty string")
    if not isinstance(expected, list) or not expected:
        raise ValueError("expected must be nonempty list")
    exp_ids = []
    for e in expected:
        if not isinstance(e, dict) or "id" not in e or "failure_contains" not in e:
            raise ValueError("expected entries need id and failure_contains")
        tid, fc = e["id"], e["failure_contains"]
        if not isinstance(tid, str) or "::" not in tid or not tid.strip():
            raise ValueError("expected.id must be 'classname::name'")
        if not isinstance(fc, str) or not fc.strip():
            raise ValueError("expected.failure_contains must be nonempty string")
        exp_ids.append(tid)
    if len(set(exp_ids)) != len(exp_ids):
        raise ValueError("duplicate ids in expected")
    findings = []

    def add(kind, test, detail):
        findings.append({"kind": kind, "test": test, "detail": detail})

    if before["test_sha256"].lower() != after["test_sha256"].lower():
        add("hash_mismatch", None, "test_sha256 differs; reports not comparable")
    if before["environment"] != after["environment"]:
        add("environment_mismatch", None, "environment differs; reports not comparable")
    bmap, bfl = _parse(before["xml"], "before")
    amap, afl = _parse(after["xml"], "after")
    if bfl:
        add("flaky_retry", None, "flaky/retry marker at suite level in before")
    if afl:
        add("flaky_retry", None, "flaky/retry marker at suite level in after")
    for label, mp in (("before", bmap), ("after", amap)):
        for tid, recs in mp.items():
            if len(recs) > 1:
                add("duplicate_id", tid, f"duplicate {tid} x{len(recs)} in {label}")
            if any(r["flaky"] for r in recs):
                add("flaky_retry", tid, f"flaky/retry tag for {tid} in {label}")
    exp_set = set(exp_ids)
    for e in expected:
        tid, fc = e["id"], e["failure_contains"]
        brecs, arecs = bmap.get(tid), amap.get(tid)
        if not brecs:
            add("missing_test", tid, f"{tid} missing in before")
        else:
            b = brecs[0]
            if b["status"] == "passed":
                add("previously_green", tid, f"{tid} already passed before")
            elif b["status"] == "error":
                add("before_error", tid, f"{tid} had error before, not assertion failure")
            elif b["status"] == "skipped":
                add("before_skipped", tid, f"{tid} skipped before; ambiguous")
            elif fc not in b["failure_text"]:
                add("failure_text_mismatch", tid, f"{tid} before text lacks {fc!r}")
        if not arecs:
            add("missing_test", tid, f"{tid} missing in after")
        else:
            a = arecs[0]
            if a["status"] == "failure":
                add("after_failure", tid, f"{tid} still failing after")
            elif a["status"] == "error":
                add("after_error", tid, f"{tid} error after")
            elif a["status"] == "skipped":
                add("after_skipped", tid, f"{tid} skipped after; ambiguous")
    for tid, brecs in bmap.items():
        if tid in exp_set:
            continue
        arecs = amap.get(tid)
        if not arecs:
            add("unrelated_missing", tid, f"unrelated {tid} disappeared after")
        else:
            b, a = brecs[0]["status"], arecs[0]["status"]
            if b == "passed" and a in ("failure", "error", "skipped"):
                add("unrelated_regression", tid, f"unrelated {tid} {b}->{a}")
    for tid in sorted(amap.keys() - bmap.keys() - exp_set):
        if any(r["status"] in ("failure", "error") for r in amap[tid]):
            add("new_failure", tid, "new test has a failure or error")
    transitions = []
    for tid in exp_ids:
        transitions.append({"test": tid,
                            "before": [r["status"] for r in bmap.get(tid, [])],
                            "after": [r["status"] for r in amap.get(tid, [])]})
    return {"ok": not findings, "findings": findings, "transitions": transitions}


DEMO = {
    "before": {
        "test_sha256": "a" * 64,
        "environment": "synthetic-demo",
        "xml": (
            '<testsuite name="demo">'
            '<testcase classname="demo.Test" name="test_fix">'
            '<failure message="assert x == 1">AssertionError: assert x == 1</failure>'
            "</testcase>"
            '<testcase classname="demo.Test" name="test_other"/>'
            "</testsuite>"
        ),
    },
    "after": {
        "test_sha256": "a" * 64,
        "environment": "synthetic-demo",
        "xml": (
            '<testsuite name="demo">'
            '<testcase classname="demo.Test" name="test_fix"/>'
            '<testcase classname="demo.Test" name="test_other"/>'
            "</testsuite>"
        ),
    },
    "expected": [{"id": "demo.Test::test_fix", "failure_contains": "assert x == 1"}],
}
