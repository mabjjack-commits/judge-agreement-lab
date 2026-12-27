"""Strict long-format import with an explicit panel and codebook."""

import csv
import json
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

FIELDS = {"item", "rater", "label"}
MAX_BYTES = 16 * 1024 * 1024
MAX_LINE = 4096
MAX_ROWS = 50_000


class DataError(ValueError):
    """A file or codebook error safe to show on stderr."""


@dataclass
class Panel:
    raters: List[str]
    labels: List[str]
    ratings: List[Tuple[int, ...]]
    groups: Optional[List[str]]
    coverage: dict


def _name(value, field):
    if (not isinstance(value, str) or not 1 <= len(value) <= 64
            or not all(c.isalnum() or c in "_.-" for c in value)):
        raise DataError(f"invalid {field}: use 1 to 64 letters, digits, dots, hyphens or underscores")
    return value


def codebook(text, field, limit):
    parts = text.split(",")
    if not 2 <= len(parts) <= limit or len(set(parts)) != len(parts):
        raise DataError(f"{field}: declare 2 to {limit} distinct comma-separated names")
    return [_name(name, field) for name in parts]


def _fields(keys):
    names = set(keys)
    if len(names) != len(keys) or names not in (FIELDS, FIELDS | {"group"}):
        raise DataError("expected item,rater,label and optional group, each exactly once")
    return "group" in names


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise DataError("duplicate JSON key")
    return obj


def _number(_):
    raise DataError("JSON fields must be strings")


def _records(path):
    ext = path.suffix.lower()
    if ext not in (".csv", ".jsonl"):
        raise DataError("expected .csv or .jsonl")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
        raise DataError("expected a regular file up to 16 MiB")
    total = 0
    grouped = None
    with path.open("rb") as source:
        for line_num, raw in enumerate(iter(lambda: source.readline(MAX_LINE + 1), b""), 1):
            try:
                total += len(raw)
                if total > MAX_BYTES or len(raw) > MAX_LINE:
                    raise DataError("file exceeds 16 MiB or line exceeds 4096 bytes")
                if line_num > MAX_ROWS + int(ext == ".csv"):
                    raise DataError("more than 50000 records")
                text = raw.decode("utf-8-sig" if line_num == 1 else "utf-8")
                if not text.strip():
                    raise DataError("blank line")
                if ext == ".csv":
                    cells = next(csv.reader([text], strict=True))
                    if line_num == 1:
                        header = cells
                        grouped = _fields(header)
                        continue
                    if len(cells) != len(header):
                        raise DataError("wrong number of CSV fields")
                    row = dict(zip(header, cells))
                else:
                    row = json.loads(text, object_pairs_hook=_object, parse_int=_number,
                                     parse_float=_number, parse_constant=_number)
                    if not isinstance(row, dict):
                        raise DataError("expected one JSON object per line")
                    has_group = _fields(row)
                    if grouped is not None and grouped != has_group:
                        raise DataError("inconsistent group field")
                    grouped = has_group
                yield line_num, {key: _name(value, key) for key, value in row.items()}
            except (ValueError, csv.Error, RecursionError) as exc:
                raise DataError(f"line {line_num}: {exc}") from exc


def load_panel(path: Path, raters: str, labels: str, missing: str = "error") -> Panel:
    judges = codebook(raters, "raters", 12)
    levels = codebook(labels, "labels", 20)
    if missing not in ("error", "drop"):
        raise DataError("missing policy must be error or drop")
    index = {label: i for i, label in enumerate(levels)}
    by_item: Dict[str, Dict[str, int]] = {}
    groups = {}
    absent = dict.fromkeys(judges, 0)
    count = 0
    for line, row in _records(path):
        item, judge = row["item"], row["rater"]
        if judge not in absent:
            raise DataError(f"line {line}: undeclared rater")
        if row["label"] not in index:
            raise DataError(f"line {line}: undeclared label")
        if "group" in row and groups.setdefault(item, row["group"]) != row["group"]:
            raise DataError(f"line {line}: group changed for the same item")
        cells = by_item.setdefault(item, {})
        if judge in cells:
            raise DataError(f"line {line}: duplicate item/rater record")
        cells[judge] = index[row["label"]]
        count += 1
    if not count:
        raise DataError("empty input")
    ratings = []
    retained_groups = [] if groups else None
    for item in sorted(by_item):
        scores = by_item[item]
        if len(scores) != len(judges):
            for judge in judges:
                if judge not in scores:
                    absent[judge] += 1
            continue
        ratings.append(tuple(scores[j] for j in judges))
        if retained_groups is not None:
            retained_groups.append(groups[item])
    dropped = len(by_item) - len(ratings)
    if dropped and missing == "error":
        raise DataError(f"{dropped} incomplete items. Only the standard report allows --missing drop.")
    if not ratings:
        raise DataError("no items with all declared raters")
    return Panel(judges, levels, ratings, retained_groups, {
        "records": count,
        "observed_items": len(by_item),
        "complete_items": len(ratings),
        "dropped_items": dropped,
        "missing_by_rater": absent,
        "missing_policy": missing,
        "retained_groups": None if retained_groups is None else len(set(retained_groups)),
    })
