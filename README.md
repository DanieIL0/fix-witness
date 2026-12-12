# Fix Witness

**The new regression test passes. Did it ever fail before the patch?**

Check whether archived JUnit results support a claimed bug fix, including the expected failure signature. Everything runs locally on Python 3.10+ with no runtime dependencies.

## Try it in a clone

```sh
python -m fix_witness demo
python -m fix_witness example
python -m fix_witness check examples/case.json
```

The demo prints a worked result. The example command prints a complete input. A check returns 0 when clear, 1 for findings, and 2 for invalid input. Read the JSON output before acting.

The bundled demo has a matching failure and a pass. The example file contains two passing runs. It intentionally exits 1 and reports `previously_green`.

## Check two existing JUnit reports

```sh
python -m fix_witness pair examples/plan.json examples/before.xml examples/after.xml
```

The example checks a stock counter. A zero count used to be reported as missing. The expected failure signature is `expected 0, got missing`. Swap in `after.xml` for both paths and watch the evidence fail.

| Input | What to record |
|---|---|
| [Plan](examples/plan.json) | Before and after run metadata, expected test IDs and a case-sensitive failure substring for each |
| [Before](examples/before.xml) | The regression tests applied to the original implementation |
| [After](examples/after.xml) | Identical test code run against the proposed fix |

Use UTF-8 JUnit XML with `testsuite` or `testsuites` roots, and unique `classname::name` identifiers. For the single-file `check` command, supply each XML string inside its run object as `xml`. The `pair` command takes explicit paths instead. Use a manifest without embedded XML in pair mode.

### Decision rules

- An expected test must have one matching failure in the earlier run and pass in the later one. Errors, skips, duplicate IDs and reported retries need review.
- Other previously passing tests cannot disappear, fail or become skipped. New failing tests are flagged. Unchanged, pre-existing failures are outside the claim about the fix.
- Both runs must declare identical test SHA-256 digests and environment names. Compute the digest over the actual test inputs in trusted CI. The synthetic fixtures use placeholder hashes.
- Archive the reports independently of the coding agent. Neither matching metadata nor a passing test proves what caused a bug or guarantees a complete fix. The tool cannot detect omitted retry history or fabricated reports.

## Use it in your workflow

```python
from fix_witness import DEMO, check

result = check(DEMO)
print(result["ok"], result["findings"])
```

Install from the repository with `python -m pip install .` for the `fix-witness` command. In Codex, open this repository and ask `$fix-witness` to explain the [case](examples/case.json). To use it elsewhere, install the CLI and copy the [skill folder](.agents/skills/fix-witness) into that project's `.agents/skills/` directory. Keep real reports local, as identifiers can be sensitive.

### Why use archived reports?

[PatchProof](https://github.com/jayadityavetsa/patchproof) runs tests against code changes. Fix Witness works when the two reports already exist, including constrained review environments where executing another patch would be inappropriate. It never invokes a shell, runs a test or follows paths from the XML. Only the explicit CLI paths are opened.

## Verification

Run `python -m unittest discover -s tests -v`. The tests use synthetic fixtures and require no external services.

Developed with AI assistance. MIT licensed.
