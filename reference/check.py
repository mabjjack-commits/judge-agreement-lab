"""Optional two-rater Cohen checks. Run from a checkout with the pinned venv."""

import json
import math
import subprocess
import sys
import tempfile
import warnings
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Full rank order, first rater, second rater. Each character is one label.
CASES = [
    ("ZBQA", "ZZBBQA", "ZBQQAA"),
    ("ZAQB", "ZZBBQA", "ZBQQAA"),
    ("ZBQWTA", "ZZZZTA", "ZZTTAA"),
    ("AB", "AAAA", "BBBB"),
    ("AB", "AABB", "BBAA"),
    ("ABC", "AAAAAAAAAB", "AAAAAAAACA"),
    ("ABCDEFGHIJKLMNOPQRST", "AATKTA", "ATKAAA"),
    ("ABC", "ABCCBA", "ABCCBA"),
    ("AB", "AAA", "AAA"),
    ("AB", "A", "B"),
]


def exact_kappa(labels, left, right, weight):
    def loss(a, b):
        if weight == "nominal":
            return int(a != b)
        return abs(labels.index(a) - labels.index(b)) ** (1 if weight == "linear" else 2)

    paired = sum(loss(a, b) for a, b in zip(left, right))
    crossed = sum(loss(a, b) for a in left for b in right)
    if crossed:
        return 1 - Fraction(len(left) * paired, crossed)


def cli(path, labels, left, right, weight):
    rows = [f"{i},{r},{v}" for r, values in [("a", left), ("b", right)]
            for i, v in enumerate(values)]
    path.write_text("item,rater,label\n" + "\n".join(rows) + "\n", encoding="utf-8")
    cmd = [sys.executable, "-E", "-s", "-B", "-m", "judge_agreement_lab", str(path),
           "--raters", "a,b", "--labels", ",".join(labels), "--weights", weight,
           "--format", "json"]
    return json.loads(subprocess.check_output(cmd, cwd=HERE.parent, timeout=30))


def main():
    if not __debug__:
        raise SystemExit("Run without -O so all checks execute.")
    pins = dict(line.split("==") for line in (HERE / "requirements.txt").read_text().splitlines())
    for pkg, pin in pins.items():
        try:
            installed = version(pkg)
        except PackageNotFoundError:
            installed = "missing"
        if installed != pin:
            raise SystemExit(f"Expected {pkg}=={pin}, found {installed}. "
                             "Install reference/requirements.txt in a separate venv.")
    from sklearn.metrics import cohen_kappa_score

    errors, scores, policies = [], {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for labels, left, right in CASES:
            assert len(left) == len(right) and set(left + right) <= set(labels)
            key = f"{labels}/{left}/{right}"
            for weight in ("nominal", "linear", "quadratic"):
                report = cli(Path(tmp) / "panel.csv", labels, left, right, weight)
                assert report["labels"] == list(labels) and report["summary"]["method"] == "cohen"
                value = report["summary"]["kappa"]
                status = report["summary"]["kappa_status"]
                exact = exact_kappa(labels, left, right, weight)
                with warnings.catch_warnings():
                    if exact is None:
                        warnings.filterwarnings("ignore", "invalid value encountered", RuntimeWarning)
                    ref = cohen_kappa_score(list(left), list(right), labels=list(labels),
                                            weights=None if weight == "nominal" else weight)
                if exact is None:
                    assert math.isnan(ref) and value is None and status == "zero_expected_disagreement"
                elif len(left) == 1:
                    assert ref == 0 and value is None and status == "single_item"
                else:
                    assert status == "ok" and value == float(exact), (key, weight, value, exact)
                    assert math.isclose(value, ref, abs_tol=1e-12, rel_tol=0), (key, weight, value, ref)
                    errors.append(abs(value - float(ref)))
                    scores.setdefault(key, {})[weight] = str(exact)
                    continue
                policies[status] = policies.get(status, 0) + 1

    # Omitting the codebook changes both order and spacing in this example.
    inferred = cohen_kappa_score(list("ZZZZTA"), list("ZZTTAA"), weights="quadratic")
    assert scores["ZBQWTA/ZZZZTA/ZZTTAA"]["quadratic"] == "12/23"
    assert math.isclose(inferred, 2/3, abs_tol=1e-12, rel_tol=0)
    assert len(errors) == 24 and policies == {"single_item": 3, "zero_expected_disagreement": 3}
    print(json.dumps({"python": sys.version.split()[0], "packages": pins, "tool": report["version"],
                      "numeric_checks": len(errors), "max_absolute_error": max(errors),
                      "exact_kappas": scores, "separate_policy_checks": policies,
                      "omitted_labels_control": float(inferred)}, indent=2, sort_keys=True,
                     allow_nan=False))


if __name__ == "__main__":
    main()
