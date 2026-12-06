"""Workflow v2: label each case with Gemini, route it, and log every call.

Pipeline for each case:
  1. build_instructions  the job description plus the chosen policy (system instruction)
  2. call_model          ask Gemini, retrying on busy-server or rate-limit errors
  3. route               escalate, human_review or auto_label
  4. log_call            append one JSON line per call to logs/runs.jsonl

Usage:
  python workflow_v2.py --policy v2 --data data/dev.csv
  python workflow_v2.py --policy v1 --limit 5
"""

# Standard library
import argparse
import csv
import json
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

# Third-party
from google import genai
from google.genai import errors, types

# This project
from label import Verdict


# ---------- Settings ----------

MODEL = "gemini-3.5-flash-lite"
MAX_ATTEMPTS = 5          # tries per case on 503 (busy) or 429 (rate limit)
SLEEP_BETWEEN_CASES = 5   # seconds, to stay under the free-tier rate limit

# Routing thresholds, set from the calibration check on the 162-case dev set
# (python eval.py): at 0.99, 28 of 154 cases go to humans and unseen mistakes
# drop from 8 to 4. Minor safety stays stricter than the default.
THRESHOLDS = {"minor_safety": 1.0}
DEFAULT_THRESHOLD = 0.99

LOG_PATH = Path("logs/runs.jsonl")

client = genai.Client()


# ---------- Types ----------

@dataclass
class CallResult:
    """Everything one model call produced, including why it failed if it did."""
    verdict: Verdict | None
    error: str | None
    attempts: int
    seconds: float
    tokens_in: int | None
    tokens_out: int | None


class Route(str, Enum):
    """The three things that can happen to a case."""
    escalate = "escalate"          # no usable answer: a human looks first
    human_review = "human_review"  # confidence below the threshold
    auto_label = "auto_label"      # confident enough to trust


# ---------- Step 1: instructions ----------

def build_instructions(policy_version: str) -> str:
    """Build the system instruction that Gemini gets on every call.

    In:  a policy version, e.g. "v2" (reads policy/v2.md).
    Out: one string: the task, the full policy text, and what to return
         (rule ID, one-sentence reason, confidence).
    """
    policy = Path(f"policy/{policy_version}.md").read_text()
    return f"""You label TikTok LIVE messages with exactly one category, using the policy below.

{policy}

Give the ID of the rule you applied, a one-sentence reason, and a confidence from 0 to 1."""


# ---------- Step 2: call the model ----------

def call_model(instructions: str, speaker: str, text: str) -> CallResult:
    """Ask Gemini to label one case, retrying if the server is busy.

    In:  the system instruction, plus who said it (streamer/viewer) and the message.
    Out: a CallResult. verdict is the parsed answer, or None if there was none;
         error says why (e.g. "blocked:PROHIBITED_CONTENT", "http:503").
    Retries 503 (busy) and 429 (rate limit) with waits of 2, 4, 8... seconds.
    Any other API error (bad key, wrong model name) stops the run.
    """
    prompt = f"Speaker: {speaker}\nMessage: {text}"
    start = time.time()
    error = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=instructions,
                    response_mime_type="application/json",
                    response_schema=Verdict,
                ),
            )
            usage = response.usage_metadata  # how many tokens were used
            if response.parsed is None:
                error = why_no_answer(response)
            return CallResult(
                verdict=response.parsed,
                error=error,
                attempts=attempt,
                seconds=round(time.time() - start, 2),
                tokens_in=usage.prompt_token_count if usage else None,
                tokens_out=usage.candidates_token_count if usage else None,
            )
        except (errors.ServerError, errors.ClientError) as e:
            # 503 (busy) and 429 (rate limit) are worth retrying
            if isinstance(e, errors.ClientError) and e.code != 429:
                raise
            error = f"http:{e.code}"
            time.sleep(2 ** attempt)
    # Only reached if every attempt hit a 503 or 429.
    return CallResult(verdict=None, error=error, attempts=MAX_ATTEMPTS,
                      seconds=round(time.time() - start, 2),
                      tokens_in=None, tokens_out=None)


def why_no_answer(response) -> str:
    """Say why Gemini gave no usable answer.

    In:  the raw response, when response.parsed is None.
    Out: "stopped:<reason>" if Gemini started replying but stopped (e.g. SAFETY),
         or "blocked:<reason>" if the input was blocked before any reply.
    """
    if response.candidates:
        reason = response.candidates[0].finish_reason
        return f"stopped:{getattr(reason, 'name', reason)}"
    feedback = response.prompt_feedback
    reason = getattr(feedback, "block_reason", None)
    return f"blocked:{getattr(reason, 'name', reason)}"


# ---------- Step 3: route ----------

def route(result: CallResult) -> Route:
    """Decide what happens to a case after the model has answered.

    In:  the CallResult from call_model.
    Out: escalate      no answer at all (blocked or failed), so a human looks first
         human_review  confidence below the label's threshold
         auto_label    confident enough to accept the model's label
    """
    verdict = result.verdict
    if verdict is None:
        return Route.escalate
    threshold = THRESHOLDS.get(verdict.label.value, DEFAULT_THRESHOLD)
    if verdict.confidence < threshold:
        return Route.human_review
    return Route.auto_label


# ---------- Step 4: log ----------

def log_call(run_id: str, policy_version: str, case: dict,
             result: CallResult, outcome: Route) -> None:
    """Write one line to logs/runs.jsonl describing this call.

    In:  the run's ID and policy, the case, the model's result and its route.
    Out: nothing returned; appends one JSON line (label, confidence, route,
         error, attempts, time taken, tokens). Appending means earlier lines
         survive if the run crashes halfway.
    """
    v = result.verdict
    entry = {
        "time": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "policy": policy_version,
        "model": MODEL,
        "case_id": case["id"],
        "route": outcome.value,
        "label": v.label.value if v else None,
        "rule_id": v.rule_id if v else None,
        "confidence": v.confidence if v else None,
        "error": result.error,
        "attempts": result.attempts,
        "seconds": result.seconds,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a") as f:
        f.write(json.dumps(entry) + "\n")


# ---------- Step 5: summary ----------

def summarise(rows: list[dict]) -> None:
    """Print how the run went, at the end of main.

    In:  the result rows main built, one per case.
    Out: nothing returned; prints
         - how many cases went to each route
         - human workload: escalated + human review, out of all cases
         - accuracy on the cases that got a label
         - cases that were wrong AND auto-labelled: mistakes no human sees
    """
    total = len(rows)
    counts = Counter(r["route"] for r in rows)
    print("\nRoutes:", dict(counts))
    human = counts["escalate"] + counts["human_review"]
    print(f"Human workload: {human}/{total}")

    labelled = [r for r in rows if r["predicted"]]
    correct = sum(r["predicted"] == r["true_label"] for r in labelled)
    print(f"Accuracy on labelled cases: {correct}/{len(labelled)}")

    missed = [r for r in rows
              if r["route"] == "auto_label" and r["predicted"] != r["true_label"]]
    print(f"Wrong AND auto-labelled (no human sees these): {len(missed)}")
    for r in missed:
        print(f"  case {r['id']}: true {r['true_label']}, predicted {r['predicted']}")


# ---------- Run ----------

def main() -> None:
    """Run every case through the pipeline and save a results CSV.

    Options (type them after the command; any you leave out use the default):
      --policy  which policy file to use: "v2" reads policy/v2.md (default v2)
      --data    which cases to run (default data/dev.csv)
      --limit   only run the first N cases, for a quick test (default: all)

    Then for each case:
    call_model -> route -> log_call, with a pause between cases.
    Saves results/wf2_policy-<policy>_<data>.csv (one row per case).
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", default="v2", help="policy version, e.g. v1 or v2")
    parser.add_argument("--data", default="data/dev.csv")
    parser.add_argument("--limit", type=int, help="only run the first N cases")
    args = parser.parse_args()

    with open(args.data, newline="") as f:
        cases = list(csv.DictReader(f))
    if args.limit:
        cases = cases[:args.limit]

    instructions = build_instructions(args.policy)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    rows = []

    for case in cases:
        result = call_model(instructions, case["speaker"], case["text"])
        outcome = route(result)
        log_call(run_id, args.policy, case, result, outcome)
        v = result.verdict
        rows.append({
            "id": case["id"],
            "true_label": case["true_label"],
            "predicted": v.label.value if v else "",
            "rule_id": v.rule_id if v else "",
            "confidence": v.confidence if v else "",
            "route": outcome.value,
            "error": result.error or "",
        })
        print(case["id"], outcome.value, v.label.value if v else result.error)
        time.sleep(SLEEP_BETWEEN_CASES)

    out = f"results/wf2_policy-{args.policy}_{Path(args.data).stem}.csv"
    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} rows to {out}")
    summarise(rows)


if __name__ == "__main__":
    main()
