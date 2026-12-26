"""Agreement on a complete fixed panel. All counts are exact until presentation."""

from collections import Counter
from itertools import combinations

from . import __version__
from .records import DataError, Panel


def _costs(size, weights):
    if weights not in ("nominal", "linear", "quadratic"):
        raise DataError("unknown weighting")
    power = 2 if weights == "quadratic" else 1
    scale = 1 if weights == "nominal" else (size - 1) ** power
    costs = [[int(i != j) if weights == "nominal" else abs(i - j) ** power
              for j in range(size)] for i in range(size)]
    return costs, scale


def _counts(table, costs):
    """Return raw matches, observed cost sum and independent cross-product cost."""
    rows = [sum(row) for row in table]
    cols = [sum(col) for col in zip(*table)]
    same = actual = independent = 0
    for i, row in enumerate(table):
        same += row[i]
        for j, count in enumerate(row):
            actual += count * costs[i][j]
            independent += rows[i] * cols[j] * costs[i][j]
    return same, actual, independent


def _summary(n, comparisons, scale, matches, actual, independent):
    # Observed cost has n terms per pair, independent cost has n^2.
    # Normalize only after pooling. The denominator test is an integer equality.
    if independent == 0:
        status = "zero_expected_disagreement"
    elif n == 1:
        status = "single_item"
    else:
        status = "ok"
    return {
        "comparisons": comparisons,
        "matches": matches,
        "exact_agreement": matches / comparisons,
        "observed_agreement": (comparisons * scale - actual) / (comparisons * scale),
        "expected_agreement": (n * comparisons * scale - independent) / (n * comparisons * scale),
        "kappa": (independent - n * actual) / independent if status == "ok" else None,
        "kappa_status": status,
    }


def analyze(panel: Panel, weights: str = "nominal") -> dict:
    """Compute equal-pair agreement and separate-marginal chance correction."""
    n, size = len(panel.ratings), len(panel.labels)
    costs, scale = _costs(size, weights)
    pairs = []
    matched = [0] * size
    disputed = [0] * size
    total_matches = total_cost = total_expected = 0
    for a, b in combinations(range(len(panel.raters)), 2):
        table = [[0] * size for _ in range(size)]
        for item in panel.ratings:
            x, y = item[a], item[b]
            table[x][y] += 1
            if x == y:
                matched[x] += 1
            else:
                disputed[x] += 1
                disputed[y] += 1
        same, actual, independent = _counts(table, costs)
        total_matches += same
        total_cost += actual
        total_expected += independent
        pairs.append({
            "row_rater": panel.raters[a],
            "column_rater": panel.raters[b],
            "table": table,
            **_summary(n, n, scale, same, actual, independent),
        })

    summary = _summary(n, n * len(pairs), scale, total_matches, total_cost, total_expected)
    summary["method"] = "cohen" if len(pairs) == 1 else "conger"
    unanimous = sum(len(set(item)) == 1 for item in panel.ratings)
    per_label = []
    for label, m, d in zip(panel.labels, matched, disputed):
        per_label.append({
            "label": label,
            "matched_pairs": m,
            "disputed_pairs": d,
            "specific_agreement": 2 * m / (2 * m + d) if m or d else None,
        })

    marginals = {}
    for index, judge in enumerate(panel.raters):
        counts = Counter(item[index] for item in panel.ratings)
        marginals[judge] = [counts[level] for level in range(size)]

    warnings = []
    if panel.coverage["dropped_items"]:
        warnings.append("Incomplete items excluded. Selective missingness can change agreement.")
    if n < 10:
        warnings.append("Fewer than 10 complete items. Estimates may be unstable.")
    if panel.groups is not None:
        counts = Counter(panel.groups)
        warnings.append("Grouped items may be dependent. Each complete item has equal weight.")
        if len(counts) < 10:
            warnings.append("Fewer than 10 retained groups. Avoid generalizing beyond this panel.")
        if max(counts.values()) * 4 > n:
            warnings.append("A group contributes over 25% of the retained items.")
    if any(p["kappa_status"] == "zero_expected_disagreement" for p in pairs):
        warnings.append("Zero expected disagreement makes at least one pair's kappa undefined.")
    if n > 1 and any(max(row) == n for row in marginals.values()):
        warnings.append("At least one rater used a single label. Inspect the marginal counts.")
    if n == 1:
        warnings.append("Kappa withheld for a single item.")
    if any(not (m or d) for m, d in zip(matched, disputed)):
        warnings.append("Unused levels retained. Their specific agreement is undefined.")

    return {
        "schema_version": 1,
        "version": __version__,
        "labels": panel.labels,
        "raters": panel.raters,
        "weights": weights,
        "marginals": marginals,
        "coverage": panel.coverage,
        "summary": summary,
        "unanimous_items": unanimous,
        "unanimity_rate": unanimous / n,
        "per_label": per_label,
        "pairs": pairs,
        "warnings": warnings,
        "scope": ("Agreement does not establish accuracy. These are descriptive results for "
                  "the retained items and named raters. Pair comparisons share observations."),
    }
