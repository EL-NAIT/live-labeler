"""Shared settings and helpers, so every script uses the same values.

Nothing here calls Gemini or needs an API key, so any script can import it.

  MODEL                         the Gemini model every script uses
  LABELS                        the five labels, in a fixed order for reports
  THRESHOLDS, DEFAULT_THRESHOLD routing thresholds (workflow_v2.py routes with
                                them; compare.py uses them to find unsure cases)
  load_policy(version)          the text of policy/<version>.md
  build_instructions(version)   the system instruction: task + policy + what to return
  load_cases(path)              a CSV as a list of rows
  load_by_id(path)              a CSV as {id: row}
"""

import csv
from pathlib import Path

MODEL = "gemini-3.5-flash-lite"

LABELS = ["gift_pressure", "scam", "minor_safety", "harassment", "no_violation"]

# Routing thresholds, set from the calibration check on the 162-case dev set
# (python eval.py): at 0.99, about 18% of cases go to humans and unseen mistakes
# drop from 7 to 4 (policy v2). Minor safety stays stricter than the default.
THRESHOLDS = {"minor_safety": 1.0}
DEFAULT_THRESHOLD = 0.99


def load_policy(version: str) -> str:
    """The full text of a policy file, e.g. "v3" reads policy/v3.md."""
    return Path(f"policy/{version}.md").read_text()


def build_instructions(policy_version: str) -> str:
    """The system instruction Gemini gets on every call.

    In:  a policy version, e.g. "v3".
    Out: one string: the task, the full policy text, and what to return
         (rule ID, one-sentence reason, confidence).
    """
    policy = load_policy(policy_version)
    return f"""You label TikTok LIVE messages with exactly one category, using the policy below.

{policy}

Give the ID of the rule you applied, a one-sentence reason, and a confidence from 0 to 1."""


def load_cases(path: str) -> list[dict]:
    """Read a CSV into a list of rows (each row a dict keyed by column name)."""
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def load_by_id(path: str) -> dict[str, dict]:
    """Read a CSV into {id: row}, for looking cases up by ID."""
    return {row["id"]: row for row in load_cases(path)}
