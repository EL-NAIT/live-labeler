"""Evaluate a saved results CSV against the answer key: no model calls.

Prints:
  1. Coverage   how many cases were scored, left out (contested), or had no answer
  2. Per label  precision, recall and F1, so one label can't hide behind the total
  3. Confusion  true label (rows) against predicted label (columns)
  4. By difficulty  clear / tricky / borderline
  5. Calibration    accuracy at each confidence level, and what each
                    auto-label threshold would let through unchecked
  6. Regression     (with --against) cases fixed and broken versus another run

Usage:
  python eval.py                                              # policy v2 run on dev
  python eval.py --results results/wf2_policy-v1_dev.csv
  python eval.py --against results/wf2_policy-v1_dev.csv      # v2 versus v1
"""

import argparse
import csv
from collections import Counter

LABELS = ["gift_pressure", "scam", "minor_safety", "harassment", "no_violation"]
SHORT = {"gift_pressure": "GP", "scam": "SC", "minor_safety": "MS",
         "harassment": "HA", "no_violation": "NV", "": "none"}
# Confidence buckets, low to high: (name, lowest value included)
BUCKETS = [("< 0.80", 0.0), ("0.80-0.89", 0.80), ("0.90-0.94", 0.90),
           ("0.95-0.99", 0.95), ("1.0", 1.0)]


def load(path: str) -> dict[str, dict]:
    """Read a CSV into {id: row}."""
    with open(path, newline="") as f:
        return {row["id"]: row for row in csv.DictReader(f)}


def scored_rows(results: dict, cases: dict, include_contested: bool) -> tuple[list, Counter]:
    """Rows that count towards accuracy, plus counts of what was left out and why.

    Left out: contested cases (the answer key isn't trusted) and cases with no
    prediction (blocked or failed; routing already sends those to a human)."""
    kept, skipped = [], Counter()
    for case_id, r in results.items():
        case = cases[case_id]
        if case.get("review") == "contested" and not include_contested:
            skipped["contested"] += 1
        elif not r["predicted"]:
            skipped["no answer (" + (r["error"] or "unknown") + ")"] += 1
        else:
            # true_label comes from the data file, not the results file, so a
            # relabel in the data also applies to runs made before it
            kept.append({**r, "true_label": case["true_label"],
                         "difficulty": case["difficulty"], "text": case["text"]})
    return kept, skipped


def per_label(rows: list) -> None:
    """Precision: of the cases predicted X, how many really were X.
    Recall: of the cases that really were X, how many were predicted X."""
    print(f"\n{'label':<14}{'precision':>10}{'recall':>8}{'F1':>7}{'true count':>12}")
    for label in LABELS:
        tp = sum(r["predicted"] == label and r["true_label"] == label for r in rows)
        pred = sum(r["predicted"] == label for r in rows)
        true = sum(r["true_label"] == label for r in rows)
        p = tp / pred if pred else 0.0
        rc = tp / true if true else 0.0
        f1 = 2 * p * rc / (p + rc) if p + rc else 0.0
        print(f"{label:<14}{p:>10.2f}{rc:>8.2f}{f1:>7.2f}{true:>12}")


def confusion(rows: list) -> None:
    """Rows are the true label, columns the predicted label. The diagonal is correct."""
    counts = Counter((r["true_label"], r["predicted"]) for r in rows)
    print("\nConfusion (rows = true, columns = predicted)")
    print("      " + "".join(f"{SHORT[l]:>5}" for l in LABELS))
    for t in LABELS:
        print(f"{SHORT[t]:<6}" + "".join(f"{counts[(t, p)]:>5}" for p in LABELS))


def by_difficulty(rows: list) -> None:
    print("\nBy difficulty")
    for d in ("clear", "tricky", "borderline"):
        g = [r for r in rows if r["difficulty"] == d]
        if g:
            ok = sum(r["predicted"] == r["true_label"] for r in g)
            print(f"  {d:<11}{ok}/{len(g)} ({ok / len(g):.0%})")


def calibration(rows: list) -> None:
    """If the model is calibrated, cases at 0.9 confidence are right about 90% of the time."""
    def bucket(c: float) -> str:
        name = BUCKETS[0][0]
        for b, low in BUCKETS:
            if c >= low:
                name = b
        return name

    print("\nCalibration: accuracy at each confidence level")
    groups: dict[str, list] = {b: [] for b, _ in BUCKETS}
    for r in rows:
        groups[bucket(float(r["confidence"]))].append(r)
    for b, _ in BUCKETS:
        g = groups[b]
        if g:
            ok = sum(r["predicted"] == r["true_label"] for r in g)
            print(f"  {b:<10} {len(g):>4} cases, {ok / len(g):.0%} correct")

    print("\nIf cases at or above a threshold were auto-labelled:")
    print(f"  {'threshold':<10}{'auto-labelled':>14}{'wrong but unseen':>18}{'to humans':>11}")
    for t in (0.80, 0.90, 0.95, 0.99, 1.0):
        auto = [r for r in rows if float(r["confidence"]) >= t]
        wrong = sum(r["predicted"] != r["true_label"] for r in auto)
        print(f"  {t:<10}{len(auto):>14}{wrong:>18}{len(rows) - len(auto):>11}")


def regression(new: dict, old: dict, cases: dict, include_contested: bool) -> None:
    """Case by case: which cases the new run fixed, and which it broke."""
    fixed, broken = [], []
    for case_id, r in new.items():
        if case_id not in old:
            continue
        if cases[case_id].get("review") == "contested" and not include_contested:
            continue
        truth = cases[case_id]["true_label"]
        was_ok = old[case_id]["predicted"] == truth
        now_ok = r["predicted"] == truth
        if now_ok and not was_ok:
            fixed.append(case_id)
        elif was_ok and not now_ok:
            broken.append(case_id)
    print(f"\nRegression versus the other run: fixed {len(fixed)}, broke {len(broken)}")
    for label, ids in (("Fixed", fixed), ("Broke", broken)):
        for i in ids:
            print(f"  {label} {i}: true {SHORT[cases[i]['true_label']]}, "
                  f"was {SHORT[old[i]['predicted']]}, now {SHORT[new[i]['predicted']]} "
                  f"| {cases[i]['text'][:60]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="results/wf2_policy-v2_dev.csv")
    parser.add_argument("--data", default="data/dev.csv")
    parser.add_argument("--against", help="an older results CSV to compare case by case")
    parser.add_argument("--include-contested", action="store_true",
                        help="also score contested cases (off by default)")
    args = parser.parse_args()

    cases = load(args.data)
    results = load(args.results)
    missing = set(results) - set(cases)
    if missing:
        parser.error(f"results have IDs not in {args.data}: {sorted(missing)[:5]}")

    rows, skipped = scored_rows(results, cases, args.include_contested)
    ok = sum(r["predicted"] == r["true_label"] for r in rows)
    print(f"{args.results}: {ok}/{len(rows)} correct ({ok / len(rows):.1%})")
    for reason, n in skipped.items():
        print(f"  left out: {n} {reason}")

    per_label(rows)
    confusion(rows)
    by_difficulty(rows)
    calibration(rows)
    if args.against:
        regression(results, load(args.against), cases, args.include_contested)


if __name__ == "__main__":
    main()
