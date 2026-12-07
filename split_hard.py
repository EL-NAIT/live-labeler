"""Split the 100 hard cases (IDs 101-200) and add them to dev and held-out.

Same method as split.py (about 20% of each label held out, seed 42), but only on
the new cases, so the original 81/19 split, and results already run on it,
stay exactly as they were.

Adds a `review` column to both files:
  reviewed   original 100 cases (checked by a reviewer who saw the labels)
  agreed     new case; a blind second reviewer gave the same label
  contested  new case; the blind reviewer disagreed. Leave out of accuracy.
"""

import csv
from pathlib import Path
import random
from collections import defaultdict

random.seed(42)

with open("data/cases_100_hard.csv", newline="") as f:
    new_rows = list(csv.DictReader(f))
new_ids = {r["id"] for r in new_rows}

# group the new cases by label
by_label = defaultdict(list)
for row in new_rows:
    by_label[row["true_label"]].append(row)

# take out about 20% of each label as held-out
new_dev, new_heldout = [], []
for label, group in by_label.items():
    random.shuffle(group)
    k = round(len(group) * 0.2)
    new_heldout += group[:k]
    new_dev += group[k:]

fields = list(new_rows[0].keys())  # the original columns plus `review`
for name, extra in [("dev", new_dev), ("heldout", new_heldout)]:
    source = f"data/{name}_v1.csv"  # the v1 split (81 / 19), made by split.py
    path = f"data/{name}_v2.csv"    # the v2 split: v1 plus the hard cases
    if Path(path).exists():
        raise SystemExit(f"{path} already exists; not overwriting it")
    with open(source, newline="") as f:
        existing = list(csv.DictReader(f))
    for r in existing:
        r.setdefault("review", "reviewed")
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(existing + extra)
    print(f"{name}: {len(existing)} + {len(extra)} = {len(existing) + len(extra)}")
