"""QA sampler: estimate how often human moderators get it wrong, from a small sample.

There are no real moderators here, so step 1 simulates them; everything after
it is what a real QA team would do.

  1. Simulate   moderators label every dev case, with mistakes. Harder cases get
                more mistakes (clear 5%, tricky 15%, borderline 25%; about 10% overall).
  2. Sample     pick cases to re-check, grouped by the moderator's label
                (the true label isn't known in real life). Every group gets a small
                random share; minor_safety is oversampled because misses there cost most.
  3. Re-check   a QA reviewer checks the sampled cases against the answer key.
  4. Estimate   error rate per group, then the overall rate weighted back to each
                group's real share, with a 95% Wilson interval. Because this is a
                simulation, it also prints the true rate, so you can see if sampling worked.
  5. Root cause count the errors found by type, so you know what to fix first.

Usage:
  python qa_sampler.py                 # default: re-check 40 cases
  python qa_sampler.py --sample 80 --seed 7
"""

import argparse
import csv
import math
import random
from collections import Counter, defaultdict

LABELS = ["gift_pressure", "scam", "minor_safety", "harassment", "no_violation"]
ERROR_RATE = {"clear": 0.05, "tricky": 0.15, "borderline": 0.25}
# Root-cause type for a mistake, by how hard the case is (the error taxonomy)
CAUSE = {"clear": "slip (careless mistake)",
         "tricky": "misread: surface words pointed the wrong way",
         "borderline": "vague policy: two readings possible"}
OVERSAMPLE = {"minor_safety": 3}   # weight for groups to check more of


def simulate_moderators(cases: list[dict], rng: random.Random) -> list[dict]:
    """Step 1: every case gets a moderator label; some are wrong, more often when hard."""
    out = []
    for c in cases:
        wrong = rng.random() < ERROR_RATE[c["difficulty"]]
        label = rng.choice([l for l in LABELS if l != c["true_label"]]) if wrong else c["true_label"]
        out.append({**c, "moderator_label": label})
    return out


def allocate(groups: dict[str, list], total: int) -> dict[str, int]:
    """Step 2a: how many to re-check per group. Each group's share is its size times
    its oversample weight, with at least 2 per group so none is skipped."""
    weight = {g: len(rows) * OVERSAMPLE.get(g, 1) for g, rows in groups.items()}
    w_sum = sum(weight.values())
    return {g: min(len(groups[g]), max(2, round(total * weight[g] / w_sum)))
            for g in groups}


def wilson(errors: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a proportion. Unlike p ± 1.96·SE, it stays inside
    0 to 1 and behaves when errors are rare or the sample is small."""
    if n == 0:
        return 0.0, 1.0
    p = errors / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/dev.csv")
    parser.add_argument("--sample", type=int, default=40, help="how many cases QA re-checks")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    rng = random.Random(args.seed)

    with open(args.data, newline="") as f:
        cases = [c for c in csv.DictReader(f) if c.get("review") != "contested"]

    # 1. Simulate the moderators' decisions
    decisions = simulate_moderators(cases, rng)

    # 2. Sample, grouped by the moderator's label
    groups = defaultdict(list)
    for d in decisions:
        groups[d["moderator_label"]].append(d)
    quota = allocate(groups, args.sample)
    queue = []
    for g, rows in groups.items():
        queue += [{**r, "group": g} for r in rng.sample(rows, quota[g])]

    # 3. Re-check: QA compares each sampled decision with the answer key
    for q in queue:
        q["error"] = q["moderator_label"] != q["true_label"]
    with open("results/qa_queue.csv", "w", newline="") as f:
        fields = ["id", "group", "moderator_label", "true_label", "error", "difficulty", "text"]
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(queue)

    # 4. Estimate: per group, then weighted back to real shares
    total_n = len(decisions)
    print(f"{total_n} decisions, {len(queue)} re-checked ({len(queue) / total_n:.0%})\n")
    print(f"{'group (moderator label)':<26}{'decisions':>10}{'checked':>9}{'errors':>8}{'rate':>7}")
    weighted = 0.0
    for g in LABELS:
        checked = [q for q in queue if q["group"] == g]
        if not checked:
            continue
        errs = sum(q["error"] for q in checked)
        rate = errs / len(checked)
        weighted += rate * len(groups[g]) / total_n
        print(f"{g:<26}{len(groups[g]):>10}{len(checked):>9}{errs:>8}{rate:>7.0%}")

    found = sum(q["error"] for q in queue)
    naive = found / len(queue)
    lo, hi = wilson(found, len(queue))
    true_rate = sum(d["moderator_label"] != d["true_label"] for d in decisions) / total_n
    print(f"\nPooled sample rate (biased by oversampling): {naive:.1%}  (95% Wilson {lo:.1%} to {hi:.1%})")
    print(f"Weighted estimate (each group at its real share): {weighted:.1%}")
    print(f"True error rate (only known because this is a simulation): {true_rate:.1%}")

    # 5. Root cause: what kind of mistakes were found
    errors = [q for q in queue if q["error"]]
    print(f"\nRoot causes of the {len(errors)} errors found")
    for cause, n in Counter(CAUSE[q["difficulty"]] for q in errors).most_common():
        print(f"  {n:>2}  {cause}")
    print("Most common mix-ups (true -> moderator)")
    for (t, m), n in Counter((q["true_label"], q["moderator_label"]) for q in errors).most_common(3):
        print(f"  {n:>2}  {t} -> {m}")
    print("\nSaved the re-check queue to results/qa_queue.csv")


if __name__ == "__main__":
    main()
