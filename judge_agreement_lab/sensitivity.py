"""Descriptive deletion diagnostics for complete, pre-grouped panels."""

from fractions import Fraction
from itertools import combinations

from . import __version__
from .metrics import _costs, _summary
from .records import DataError, Panel

MAX_GROUPS = 256


class _Totals:
    """Observed disagreement is additive. Expected disagreement is not."""

    def __init__(self, raters, levels):
        self.n = self.matches = self.cost = 0
        self.margins = [[0] * levels for _ in range(raters)]

    def add(self, item, matches, cost):
        self.n += 1
        self.matches += matches
        self.cost += cost
        for margin, label in zip(self.margins, item):
            margin[label] += 1

    def excluding(self, other, costs, scale):
        n = self.n - other.n
        cost = self.cost - other.cost
        matches = self.matches - other.matches
        # Cross each remaining rater margin against the sum of the previous
        # margins. Each unordered pair contributes exactly once.
        prior = [0] * len(costs)
        expected = 0
        for full, removed in zip(self.margins, other.margins):
            margin = [a - b for a, b in zip(full, removed)]
            for count, row in zip(margin, costs):
                if count:
                    expected += count * sum(x * y for x, y in zip(prior, row))
            for i, count in enumerate(margin):
                prior[i] += count
        r = len(self.margins)
        pairs = n * r * (r - 1) // 2
        report = _summary(n, pairs, scale, matches, cost, expected)
        # Use exact values for changes, extrema and ties before rendering.
        kappa = (Fraction(expected - n * cost, expected)
                 if report["kappa_status"] == "ok" else None)
        observed = Fraction(pairs * scale - cost, pairs * scale)
        return report, kappa, observed


def _extreme(values, select):
    defined = [v for v in values if v is not None]
    if not defined:
        return None
    value = select(defined)
    return {"value": float(value),
            "groups": [i for i, v in enumerate(values, 1) if v == value]}


def leave_one_group_out(panel: Panel, weights: str = "nominal") -> dict:
    """Keep the panel and codebook fixed. Return no names or individual ratings."""
    if not panel.groups or len(panel.groups) != len(panel.ratings):
        raise DataError("group sensitivity requires a group for every item")
    if panel.coverage["dropped_items"] or panel.coverage["missing_policy"] != "error":
        raise DataError("group sensitivity requires a complete panel without dropping items")
    names = set(panel.groups)
    if not 2 <= len(names) <= MAX_GROUPS:
        raise DataError(f"group sensitivity requires 2 to {MAX_GROUPS} groups")
    r, k = len(panel.raters), len(panel.labels)
    costs, scale = _costs(k, weights)
    blocks = {key: _Totals(r, k) for key in sorted(names)}
    total = _Totals(r, k)
    for key, item in zip(panel.groups, panel.ratings):
        matches = cost = 0
        for a, b in combinations(item, 2):
            matches += a == b
            cost += costs[a][b]
        blocks[key].add(item, matches, cost)
        total.add(item, matches, cost)

    full, reference, initial = total.excluding(_Totals(r, k), costs, scale)
    rows, kappas, shifts, observed = [], [], [], []
    for index, block in enumerate(blocks.values(), 1):
        result, value, agreement = total.excluding(block, costs, scale)
        delta = None if reference is None or value is None else value - reference
        kappas.append(value)
        shifts.append(None if delta is None else abs(delta))
        observed.append(agreement)
        rows.append({
            "group_index": index, "removed_items": block.n, "remaining_items": total.n - block.n,
            "kappa_change": None if delta is None else float(delta),
            "observed_change": float(agreement - initial), **result,
        })

    warnings = ["Groups can be dependent. Larger groups contribute more items.",
                "Small groups or counts can reveal information. Keep the report local."]
    if len(names) == 10:
        warnings.append("Each omission leaves only nine groups. Avoid generalization.")
    if len(names) < 10:
        warnings.append("Fewer than 10 groups. Do not generalize beyond this panel.")
    if any(block.n * 4 > total.n for block in blocks.values()):
        warnings.append("A group contributes over 25% of all items.")
    if any(row["remaining_items"] < 10 for row in rows):
        warnings.append("At least one omission leaves fewer than 10 items.")
    if None in kappas:
        warnings.append("Undefined kappas are listed but excluded from kappa extrema.")
    return {
        "schema": "group-sensitivity/v1", "version": __version__,
        "method": "cohen" if r == 2 else "conger", "weights": weights,
        "items": total.n, "rater_count": r, "level_count": k, "groups": len(names),
        "index_order": "1-based, sorted by group in Unicode code point order",
        "full": full, "omissions": rows, "defined_kappas": len(names) - kappas.count(None),
        "extremes": {
            "min_kappa": _extreme(kappas, min), "max_kappa": _extreme(kappas, max),
            "max_abs_kappa_change": _extreme(shifts, max),
            "min_observed": _extreme(observed, min), "max_observed": _extreme(observed, max),
        },
        "warnings": warnings,
        "scope": ("Descriptive only. Each change is omitted-panel minus full-panel. "
                  "No confidence interval, significance, accuracy or exclusion recommendation."),
    }
