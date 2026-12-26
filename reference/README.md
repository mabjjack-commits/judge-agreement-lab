# Optional comparison with scikit-learn 1.8.0

[简体中文](README.zh-CN.md) · [Recorded run](result.json) · [Pinned packages](requirements.txt)

The recorded run used judge-agreement-lab 0.1.0 at [`e567153`](https://github.com/mabjjack-commits/judge-agreement-lab/tree/e567153f60b81b80b5425d08b77b0dad20e23704) with CPython 3.12.15 on macOS 26.6.2 arm64. The script runs `python -m judge_agreement_lab` from the current checkout against temporary synthetic CSV files. It never contacts an external service.

## Reproduce from the repository root

Use a fresh checkout and a dedicated CPython 3.12 environment. The scientific stack requires Python ≥3.11. These instructions target a system with matching PyPI wheels (macOS 14+ arm64 for the tested wheels). Other platforms and interpreters are unverified. Only installation needs the network. Use an empty environment separate from normal development.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -r reference/requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -I reference/check.py
```

Success prints JSON and exits 0. A failed check or missing dependency exits nonzero. Numeric tolerances apply across builds, so compare the measurements rather than requiring identical output bytes. The check lives only in the repository. It adds no runtime dependency and leaves `python3 -m unittest discover -s tests` unchanged.

## What the check covers

Pass both raters' labels and the **same full ordered codebook** to [cohen_kappa_score](https://scikit-learn.org/1.8/modules/generated/sklearn.metrics.cohen_kappa_score.html). Nominal uses `weights=None`. Linear and quadratic use absolute and squared rank distances. An unused grade still occupies a rank.

For n items, let D be total paired loss and C total loss across all n² cross-rater item combinations. With n ≥ 2 and C > 0, the independent rational check computes κ = 1 − nD/C. The CLI must equal the float conversion of this fraction and agree with scikit-learn within absolute tolerance 10⁻¹². The [script](check.py) checks 8 panels × 3 weights. Maximum absolute difference in the saved run was 1.11 × 10⁻¹⁶. Each result key gives the codebook followed by the two rating sequences.

| Rater A / B | Ordered labels | Linear κ | Quadratic κ |
| --- | --- | ---: | ---: |
| ZZBBQA / ZBQQAA | Z,B,Q,A | 1/2 | 37/49 |
| ZZBBQA / ZBQQAA | Z,A,Q,B | 5/23 | 1/5 |
| ZZZZTA / ZZTTAA | Z,B,Q,W,T,A | 20/47 | 12/23 |

Omitting `labels` in the last case changes ordering and removes unused levels, giving quadratic κ ≈ 2/3. That control is excluded from the error statistic.

Identical constant columns give zero expected disagreement (CLI null, reference NaN). For a single disputed item the CLI withholds κ and the reference returns 0. These six policy checks are recorded separately. The comparison covers complete two-rater data only. It does not validate multi-rater Conger κ, missing-data handling or accuracy.
