# Judge Agreement Lab

[简体中文](README.zh-CN.md) · Python 3.9+ · [MIT](LICENSE) · Standard library at runtime

Two judges agree on 9 of 10 items. Is that surprising? In the [synthetic skew example](examples/skew.csv), A always says **keep** and B says **keep** nine times. Their exact agreement is 90%. Independent draws with these same label frequencies also agree 90% of the time. Cohen’s κ is therefore **0**.

This offline CLI reports the counts behind the coefficient, the labels involved in disagreements, and which rater pairs differ. It measures agreement among a fixed set of raters on a shared rubric. No reference answers are used. Two judges can agree and both be wrong. All examples are invented.

## Run it

From the source directory, run without installing or downloading anything.

```sh
python3 -m judge_agreement_lab examples/skew.csv --raters A,B --labels keep,revise
python3 -m judge_agreement_lab examples/pair.csv --raters A,B --labels low,mid,high --weights linear
python3 -m judge_agreement_lab examples/panel.jsonl --raters A,B,C --labels low,high --format json
```

For an installed command, use a virtual environment. Building from source with pip may download build tools. For offline installation with an existing wheel, replace the install line with `python -m pip install --no-index --no-deps /path/to/judge_agreement_lab-0.2.0-py3-none-any.whl`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
judge-agreement-lab --help
judge-agreement-lab examples/partial.csv --raters A,B,C --labels red,blue --missing drop
```

### Checks you can do by hand

[Six ordinal items](examples/pair.csv) produce the following count table. The first named rater defines rows. Every declared level is retained, even when unused.

| A / B | low | mid | high |
| --- | ---: | ---: | ---: |
| low | 1 | 1 | 0 |
| mid | 0 | 2 | 0 |
| high | 1 | 0 | 1 |

Four items match exactly. The two disagreements span one and two steps. With linear weights the first disagreement earns half credit and the second earns none. The observed agreement is 4.5/6. The expected value uses the separate margins (2,2,2) and (2,3,1).

| `--weights` | Exact | Observed | Expected | Cohen’s κ |
| --- | ---: | ---: | ---: | ---: |
| `nominal` (default) | 4/6 | 4/6 | 1/3 | 1/2 |
| `linear` | 4/6 | 3/4 | 7/12 | 2/5 |
| `quadratic` | 4/6 | 19/24 | 17/24 | 2/7 |

In the [three-rater example](examples/panel.jsonl), 2 of 4 items are unanimous. Eight of the 12 item-pair comparisons agree. Expected agreements for AB, AC and BC are 1/2, 1/2 and 3/8. Their mean is 11/24, so Conger’s κ is **(16/24 − 11/24)/(1 − 11/24) = 5/13**. Averaging the individual κ values would give 0.4, a different statistic.

## Does one group drive the result?

Choose the session or task family **before** reviewing the scores. With a complete panel, add `--leave-one-group-out` to see what changes when each group is omitted in turn. The full result always stays in the report. The input file is never edited.

```sh
python3 -m judge_agreement_lab examples/dominant.csv --raters A,B --labels x,y --leave-one-group-out
python3 -m judge_agreement_lab examples/balanced.csv --raters A,B --labels x,y --leave-one-group-out --format json
python3 -m judge_agreement_lab examples/panel.jsonl --raters A,B,C --labels low,high --leave-one-group-out
```

| Synthetic panel | Full κ | Group omitted | Items left | Observed agreement | κ after omission |
| --- | ---: | --- | ---: | ---: | ---: |
| [Concentrated matches](examples/dominant.csv) | 1/3 | 1 | 4 | 0 | −1 |
| Same panel | 1/3 | 2 or 3 separately | 10 | 4/5 | 3/5 |
| [Evenly distributed matches](examples/balanced.csv) | 1/2 | Any one | 16 | 3/4 | 1/2 |
| [Three raters](examples/panel.jsonl) | 5/13 | Either one | 2 | 2/3 | 0 |

In the first case group 1 supplies all eight matches. Removing it changes κ by −4/3. In the last case observed agreement stays at 2/3 but the expected agreement rises from 11/24 to 2/3 as the label frequencies change. Investigate the mix of items and the rubric. Do not discard a group based on this diagnostic.

- Supply 2–256 distinct groups and all declared ratings. Ungrouped records, one group, incomplete panels, repeated switches or `--missing drop` exit 2. Wholly absent items or groups are invisible. The diagnostic keeps the same raters, levels (including unused ranks), weights and equal item contributions. It recomputes each rater's margins after every omission. Larger groups therefore have more weight.
- The separate `group-sensitivity/v1` report gives the full result and every omission. Changes equal the remaining value minus the full value. Group indices start at 1 in Unicode code point order of the original group names. Map these positions locally. Names, labels and individual ratings are omitted, but small counts and changes can still reveal group information. Keep the report local.
- `extremes` lists all tied indices for each observed or κ endpoint and for the largest absolute κ change. Each index is a separate omission. Look up remaining counts in `omissions`. Comparisons and changes use exact fractions before display. Undefined κ values stay visible with their status and are excluded from κ extrema. If no value qualifies the extremum is null (NA). One remaining item still has observed agreement. The ordinary κ rules below apply.
- No independence assumption is needed for this description. Related groups can move together and a small number of groups gives little evidence of stability. The range is neither a confidence interval nor a significance test. Agreement cannot establish accuracy. Removing groups one at a time cannot diagnose every joint effect.
- The standard report keeps schema version 1. Package version 0.2.0 identifies this addition. For n items, r raters, k levels and g groups, the diagnostic after parsing takes O(n r² + g r k² + g log g) time and O(g r k + k²) extra space. Counts are accumulated once, then each group is subtracted from totals.

## Data contract

Supply one regular UTF-8 file ending in `.csv` or `.jsonl`. An initial BOM is accepted. Use a CSV header or one JSON object per physical line. Use anonymous identifiers and a single rubric per file. All fields are strings, including numeric-looking grades.

```csv
item,rater,label,group
x1,A,low,session1
x1,B,mid,session1
```

```jsonl
{"item":"x1","rater":"A","label":"low","group":"session1"}
{"item":"x1","rater":"B","label":"mid","group":"session1"}
```

| Field | Contract |
| --- | --- |
| `item` | Shared identifier. Each item/rater combination occurs at most once. |
| `rater` | Member of the full `--raters` roster, 2–12 distinct identifiers in table order. |
| `label` | Member of the full `--labels` codebook, 2–20 distinct levels. Specify ordinal levels in rank order, including unused ranks. |
| `group` | Optional dependency block such as a session. Use it on all records or none, and keep it constant within each item. |

- Identifiers and labels use 1–64 Unicode alphanumeric characters or `_.-`. Matching is case-sensitive and literal. No whitespace trimming, numeric conversion or Unicode normalization. Use comma-separated lists without spaces. For negative-looking labels use `--labels=-1,0,1`.
- No extra fields, blank lines, multiline records, duplicate headers, duplicate JSON keys, empty values, undeclared names, duplicate ratings or repeated policy flags. Limits are 50,000 records, 16 MiB per file and 4,096 bytes per line including its ending.
- An absent record means a missing rating. A blank label or JSON null is invalid. By default any missing rating fails validation. `--missing drop` first validates all records, then excludes every incomplete item from **every pair**. It reports excluded item counts and missing counts per rater. No imputation. Selective omissions can bias the retained panel. Items with no records at all are invisible. No complete items is an error.
- For rotating panels or designs where few items have all raters, this complete-case approach may be unsuitable. A group field does not change weighting. Each retained item contributes equally, so larger groups count more. Grouped observations can be dependent.

## Definitions and limitations

For K levels indexed by position and gap d = |i − j|, credit is 1 for an exact match and 0 otherwise under nominal weighting. Linear credit is 1 − d/(K−1). Quadratic credit is 1 − (d/(K−1))². Rank spacing is uniform regardless of label text. Use distance weights only when the ordering and costs fit the rubric. Choose them before inspecting the result.

For each unordered rater pair, let T be its count table on n complete items, r and c the row and column totals, and W the credit matrix.

```text
observed = sum(T[i,j] × W[i,j]) / n
expected = sum(r[i] × c[j] × W[i,j]) / n²
kappa    = (observed − expected) / (1 − expected)
```

With two raters this is Cohen’s κ. For more raters, the implementation takes equal-weight means of observed and expected agreement **separately** before applying the formula, using each rater's own margins. This is the pairwise Conger formulation with the same weights for each pair. A pair with no expected disagreement still contributes its observed and expected values to the panel. See [weighted Cohen and Conger definitions, equations 7–12 for the panel](https://link.springer.com/article/10.1007/s11336-022-09844-y). The code uses integer disagreement costs through the final division.

- Exact agreement always counts equal labels. Unanimity requires all raters to match. For label L, M counts comparisons where both choose L, D counts those where only one does. Specific agreement is 2M/(2M + D), undefined for unused labels. Each mismatch appears under both labels involved.
- When expected agreement is 1, the denominator is zero. [Constant identical ratings](examples/constant.csv) have exact agreement 1 and undefined κ. Check `kappa_status` for `zero_expected_disagreement`. With one item and nonzero denominator, policy withholds κ as `single_item`. Otherwise the status is `ok`. Negative κ values are preserved.
- Fewer than 10 complete items, fewer than 10 observed groups, or a group above 25% of retained items are caution flags only. Pair comparisons reuse ratings. No confidence intervals, significance tests, accuracy estimates, or quality grades are inferred. Shared biases, common training data, skewed label frequencies and selective missingness can affect interpretation.

## Reports and verification

Markdown is the default. The standard JSON report (schema version 1) includes `coverage`, `marginals`, `summary`, `pairs` with every count table, `per_label`, unanimity, warnings and scope. The `labels` array fixes the column order in margins and both axes of all tables. Rates are fractions. Undefined values appear as JSON null or Markdown NA. Reports contain rater IDs and labels, so use anonymous names. Successful reports return 0 even for undefined κ. Errors return 2 with diagnostics on stderr.

```sh
python3 -m unittest discover -s tests -v
```

Tests use an independent rational-arithmetic reference that crosses all items for expected agreement. They enumerate 494 binary tables, 714 three-level tables under all weightings and 512 three-rater binary assignments. They also check permutations, invalid input and the actual command-line entry point.
