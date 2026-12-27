"""Render agreement reports without exposing item or group identifiers."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .metrics import analyze
from .records import DataError, load_panel
from .sensitivity import leave_one_group_out


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            raise argparse.ArgumentError(self, "supply this option only once")
        setattr(namespace, self.dest, True if self.nargs == 0 else values)


def _arguments(argv):
    parser = argparse.ArgumentParser(
        prog="judge-agreement-lab", allow_abbrev=False,
        description="Measure agreement among a fixed panel on a shared set of items.",
        epilog="Fields: item,rater,label and optional group. Use anonymous strings.",
    )
    parser.add_argument("file", type=Path, help="one UTF-8 CSV or JSONL file")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    parser.add_argument("--raters", action=_Once, required=True, metavar="A,B,...",
                        help="full panel in table order, 2 to 12 distinct IDs")
    parser.add_argument("--labels", action=_Once, required=True, metavar="L,M,H",
                        help="full codebook, 2 to 20 levels in rank order for ordinal weights")
    parser.add_argument("--weights", action=_Once, choices=["nominal", "linear", "quadratic"],
                        help="nominal by default, use rank distances for ordinal labels only")
    parser.add_argument("--missing", action=_Once, choices=["error", "drop"],
                        help="reject incomplete items (default) or drop whole items")
    parser.add_argument("--leave-one-group-out", action=_Once, nargs=0,
                        help="separate sensitivity report for complete panels with 2-256 groups")
    parser.add_argument("--format", action=_Once, choices=["json", "markdown"],
                        help="Markdown by default, JSON includes pair tables in the standard report")
    return parser.parse_args(argv)


def _num(x):
    return "NA" if x is None else f"{x:.10g}"


def _table(header, rows):
    body = [header, ["---"] * len(header), *rows]
    return ["| " + " | ".join(map(str, row)) + " |" for row in body]


def markdown(report):
    c, s = report["coverage"], report["summary"]
    missing = ", ".join(f"`{j}` {n}" for j, n in c["missing_by_rater"].items())
    lines = [
        "# Judge agreement",
        "",
        report["scope"],
        "",
        f"**{c['complete_items']} of {c['observed_items']} items retained** "
        f"({c['records']} records, {c['dropped_items']} dropped, policy `{c['missing_policy']}`).",
        f"Missing ratings by rater — {missing}.",
    ]
    if c["retained_groups"] is not None:
        lines.append(f"Retained groups — {c['retained_groups']}.")
    lines += [
        "",
        f"## {s['method'].title()} kappa ({report['weights']})",
        "",
        f"Exact agreement **{_num(s['exact_agreement'])}** "
        f"({s['matches']}/{s['comparisons']} pair comparisons). "
        f"All raters agreed on {report['unanimous_items']} items "
        f"({_num(report['unanimity_rate'])}).",
        "",
        f"Observed agreement {_num(s['observed_agreement'])}, "
        f"expected agreement {_num(s['expected_agreement'])}, "
        f"kappa **{_num(s['kappa'])}** (`{s['kappa_status']}`).",
        "",
        "## Label use by rater",
        "",
    ]
    labels = [f"`{label}`" for label in report["labels"]]
    lines += _table(["Rater", *labels], [
        [f"`{judge}`", *counts] for judge, counts in report["marginals"].items()
    ])
    lines += [
        "",
        "## Exact agreement by label",
        "",
        "Each disagreement counts for both labels involved. Specific agreement is 2M / (2M + D).",
        "",
    ]
    lines += _table(["Label", "Matched pairs M", "Disputed pairs D", "Specific agreement"], [
        [f"`{row['label']}`", row["matched_pairs"], row["disputed_pairs"],
         _num(row["specific_agreement"])] for row in report["per_label"]
    ])
    if len(report["pairs"]) == 1:
        pair = report["pairs"][0]
        lines += ["", f"## Counts by `{pair['row_rater']}` (rows) and "
                  f"`{pair['column_rater']}` (columns)", ""]
        lines += _table(["Label", *labels], [
            [label, *counts] for label, counts in zip(labels, pair["table"])
        ])
    else:
        lines += ["", "## Pairwise Cohen kappa", "", "JSON includes every count table.", ""]
        lines += _table(["Rows", "Columns", "Exact", "Observed", "Expected", "Kappa", "Status"], [
            [f"`{p['row_rater']}`", f"`{p['column_rater']}`", _num(p["exact_agreement"]),
             _num(p["observed_agreement"]), _num(p["expected_agreement"]),
             _num(p["kappa"]), f"`{p['kappa_status']}`"] for p in report["pairs"]
        ])
    if report["warnings"]:
        lines += ["", "## Cautions", ""] + ["- " + w for w in report["warnings"]]
    return "\n".join(lines)


def _group_markdown(report):
    full = report["full"]
    lines = [
        "# Leave-one-group-out sensitivity", "", report["scope"], "",
        f"{report['method'].title()} kappa ({report['weights']}) on {report['items']} items, "
        f"{report['groups']} groups and {report['rater_count']} fixed raters.",
        f"Full panel: observed {_num(full['observed_agreement'])}, "
        f"expected {_num(full['expected_agreement'])}, kappa {_num(full['kappa'])} "
        f"({full['kappa_status']}).",
        "", "Group index: " + report["index_order"] + ".", "",
    ]
    lines += _table(["Omit", "Removed", "Left", "Observed", "Change obs.", "Expected",
                     "Kappa", "Change kappa", "Status"], [
        [row["group_index"], row["removed_items"], row["remaining_items"],
         _num(row["observed_agreement"]), _num(row["observed_change"]),
         _num(row["expected_agreement"]), _num(row["kappa"]),
         _num(row["kappa_change"]), row["kappa_status"]] for row in report["omissions"]
    ])
    lines += ["", f"Defined omission kappas: {report['defined_kappas']}/{report['groups']}.", ""]
    for key, point in report["extremes"].items():
        label = key.replace("_", " ").capitalize()
        if point is None:
            lines.append(f"- {label}: NA")
        else:
            indices = ", ".join(map(str, point["groups"]))
            lines.append(f"- {label}: {_num(point['value'])} (omit individually: {indices})")
    lines += ["", "## Cautions", ""] + ["- " + w for w in report["warnings"]]
    return "\n".join(lines)


def main(argv=None):
    args = _arguments(argv)
    try:
        if args.leave_one_group_out and args.missing == "drop":
            raise DataError("group sensitivity requires --missing error and a complete panel")
        panel = load_panel(args.file, args.raters, args.labels, args.missing or "error")
        if args.leave_one_group_out:
            report = leave_one_group_out(panel, args.weights or "nominal")
            render = _group_markdown
        else:
            report = analyze(panel, args.weights or "nominal")
            render = markdown
    except (DataError, OSError) as exc:
        detail = exc.strerror if isinstance(exc, OSError) else str(exc)
        print(f"judge-agreement-lab: {detail}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False)
          if args.format == "json" else render(report))
    return 0
