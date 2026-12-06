"""Compare workflow v2 and the agent on the same cases, from their saved results.

Nothing is re-run: both sides are read from files the same way.
  workflow v2   results/wf2_policy-v2_dev.csv, tokens from logs/runs.jsonl
  agent         results/agent_dev.csv (tokens are in the CSV)

Contested cases are left out, as in eval.py. The rest are grouped so the
comparison stays honest:
  borderline     marked borderline in the data before any model ran (the fair test)
  workflow_miss  cases workflow v2 got wrong, picked after seeing its results,
                 so this group is biased toward the agent
  other          anything else the agent was run on

A last block covers the cases workflow v2 is unsure about (below its routing
threshold, read from workflow_v2.py), which is where the agent is meant to work.

Usage:
  python compare.py
"""

import ast
import csv
import json
from pathlib import Path

DATA = "data/dev.csv"
WORKFLOW_RESULTS = "results/wf2_policy-v2_dev.csv"
WORKFLOW_LOG = Path("logs/runs.jsonl")
AGENT_RESULTS = "results/agent_dev.csv"


def load_csv(path: str) -> dict[str, dict]:
    """Read a CSV into {id: row}."""
    with open(path, newline="") as f:
        return {row["id"]: row for row in csv.DictReader(f)}


def workflow_tokens() -> dict[str, int]:
    """Tokens (in + out) per case from the most recent full workflow v2 run on dev.

    A "full run" is the policy v2 run that covered the most cases, so a
    5-case --limit test run is never picked by mistake."""
    runs: dict[str, list[dict]] = {}
    with WORKFLOW_LOG.open() as f:
        for line in f:
            e = json.loads(line)
            if e["policy"] == "v2":
                runs.setdefault(e["run_id"], []).append(e)
    if not runs:
        return {}
    biggest = max(len(entries) for entries in runs.values())
    latest_full = max(r for r, entries in runs.items() if len(entries) == biggest)
    return {e["case_id"]: (e["tokens_in"] or 0) + (e["tokens_out"] or 0)
            for e in runs[latest_full]}


def workflow_thresholds() -> tuple[dict, float]:
    """Read THRESHOLDS and DEFAULT_THRESHOLD straight from workflow_v2.py, so the two
    files can't disagree. (Parsed, not imported: importing would need an API key.)"""
    found = {}
    for node in ast.parse(Path("workflow_v2.py").read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("THRESHOLDS", "DEFAULT_THRESHOLD"):
                found[name] = ast.literal_eval(node.value)
    return found["THRESHOLDS"], found["DEFAULT_THRESHOLD"]


def is_unsure(wf_row: dict, thresholds: dict, default: float) -> bool:
    """True if workflow v2 sends this case to a human: no answer, or confidence
    below the threshold for its label. Same rule as route() in workflow_v2.py."""
    if not wf_row["predicted"]:
        return True
    return float(wf_row["confidence"]) < thresholds.get(wf_row["predicted"], default)


def report(name: str, rows: list[dict]) -> None:
    """Accuracy and tokens for one group, plus every case where the two differ."""
    n = len(rows)
    wf_ok = sum(r["workflow"] == r["true"] for r in rows)
    ag_ok = sum(r["agent"] == r["true"] for r in rows)
    wf_t = sum(r["wf_tokens"] for r in rows)
    ag_t = sum(r["agent_tokens"] for r in rows)
    print(f"\n{name} ({n} cases)")
    print(f"  Correct: workflow {wf_ok}/{n}, agent {ag_ok}/{n}")
    ratio = f" ({ag_t / wf_t:.1f}x)" if wf_t else ""
    print(f"  Tokens:  workflow {wf_t}, agent {ag_t}{ratio}")
    for r in rows:
        if r["workflow"] != r["agent"]:
            print(f"  Differ on case {r['id']}: true {r['true']}, "
                  f"workflow {r['workflow'] or '-'}, agent {r['agent'] or '-'}")


def group_of(case: dict, wf_row: dict) -> str:
    """Which comparison group a case belongs to (see the top of the file)."""
    if case["difficulty"] == "borderline":
        return "borderline"
    if wf_row["predicted"] != case["true_label"]:
        return "workflow_miss"
    return "other"


def main() -> None:
    cases = load_csv(DATA)
    wf = load_csv(WORKFLOW_RESULTS)
    agent = load_csv(AGENT_RESULTS)
    wf_tok = workflow_tokens()
    thresholds, default = workflow_thresholds()
    unsure_rows = []

    groups: dict[str, list[dict]] = {}
    contested = []
    for case_id, a in agent.items():
        case = cases[case_id]
        if case.get("review") == "contested":
            contested.append(case_id)   # answer key in doubt: same rule as eval.py
            continue
        row = {
            "id": case_id,
            "true": case["true_label"],
            "workflow": wf[case_id]["predicted"],
            "agent": a["predicted"],
            "wf_tokens": wf_tok.get(case_id, 0),
            "agent_tokens": int(a["tokens_in"]) + int(a["tokens_out"]),
        }
        groups.setdefault(group_of(case, wf[case_id]), []).append(row)
        if is_unsure(wf[case_id], thresholds, default):
            unsure_rows.append(row)

    if contested:
        print(f"Left out {len(contested)} contested cases: {', '.join(contested)}")
    for name in ("borderline", "workflow_miss", "other"):
        if groups.get(name):
            report(name, groups[name])

    # The question the design asks: on the cases the workflow itself is unsure
    # about (it would send them to a human), does the agent do better?
    # These overlap the groups above.
    if unsure_rows:
        report(f"unsure: workflow sends these to a human (default {default}, "
               f"{thresholds})", unsure_rows)


if __name__ == "__main__":
    main()
