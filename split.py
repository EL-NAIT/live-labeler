import csv
import random 
from collections import defaultdict

random.seed(42)

with open("data/cases_100_moderate.csv", newline="") as f:
    rows = list(csv.DictReader(f))
fields = list(rows[0].keys())

# group cases by label 
by_label = defaultdict(list)
for row in rows: 
    by_label[row["true_label"]].append(row)

# take out about 20% of each label as held-out
dev, heldout = [], []
for label, group in by_label.items():
    random.shuffle(group)
    k = round(len(group) * 0.2)
    heldout += group[:k]
    dev += group[k:]

for name, data in [("dev", dev), ("heldout", heldout)]:
    # writes the v1 split (81 / 19); the files in use are the v2 split
    with open(f"data/{name}_v1.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(data)
        
print("dev:", len(dev), "heldout:", len(heldout))