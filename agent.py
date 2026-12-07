"""Agent for unsure cases: investigates with read-only tools, then recommends a label.

Tools:
  get_rule            look up one rule (or the precedence order) in the policy (AGENT_POLICY)
  find_similar_cases  the 3 dev cases closest in meaning, with their correct labels

Pipeline for each case (like workflow_v2.py):
  investigate -> parse_answer -> log_run, then a results CSV and a summary.

Usage:
  python agent.py --ids 19                          # one case
  python agent.py --difficulty borderline --ids 19 74
  python agent.py --data data/heldout_v2.csv --difficulty borderline
  python agent.py --difficulty borderline --ids 19 74 --resume   # skip cases already logged
"""

import argparse
import asyncio
import csv
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from google.adk.agents import Agent
from google.adk.agents.invocation_context import LlmCallsLimitExceededError
from google.adk.agents.run_config import RunConfig
from google.adk.runners import InMemoryRunner
from google.genai import errors, types
from sentence_transformers import SentenceTransformer

from common import MODEL, load_cases, load_policy

# The agent was built and measured with policy v2; change this to try v3.
AGENT_POLICY = "v2"
POLICY_TEXT = load_policy(AGENT_POLICY)

# Small multilingual embedding model, run locally (handles Singlish and Malay too).
EMBED_MODEL = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")

# Precedents come from the dev set only, never held-out.
DEV_CASES = load_cases("data/dev_v2.csv")
# Embed every dev case once at start-up, not on every lookup.
DEV_VECTORS = EMBED_MODEL.encode([c["text"] for c in DEV_CASES])

# The case being investigated. Our code sets this before each run, not the agent,
# so find_similar_cases can never hand back the case's own label.
_current_case_id = None


def set_current_case(case_id: str) -> None:
    """Called by our code (not a tool) before the agent starts on a case."""
    global _current_case_id
    _current_case_id = case_id


def get_rule(rule_id: str) -> str:
    """Return the full text of one policy rule, such as 'MS-1', or 'Precedence'
    for the tie-break order. Use it to check a rule's exact wording and examples."""
    # Every section starts with "## ". Adding "\n" at the front means the first
    # section splits off the same way as the rest.
    for section in ("\n" + POLICY_TEXT).split("\n## "):
        if section.startswith(rule_id):
            return "## " + section.strip()
    return f"No rule with ID {rule_id}."


def find_similar_cases(text: str) -> list[dict]:
    """Return the 3 past cases closest in meaning to this message, with their
    correct labels. Use them as precedents for how similar messages were labelled."""
    query = EMBED_MODEL.encode([text])
    scores = EMBED_MODEL.similarity(query, DEV_VECTORS)[0].tolist()  # cosine similarity
    ranked = sorted(zip(scores, DEV_CASES), key=lambda pair: pair[0], reverse=True)
    results = []
    for score, case in ranked:
        if case["id"] == _current_case_id:
            continue  # never return the case being investigated
        results.append({"text": case["text"], "label": case["true_label"],
                        "similarity": round(score, 2)})
        if len(results) == 3:
            break
    return results


# ---------- The agent ----------


INVESTIGATOR_INSTRUCTION = """You investigate one unsure TikTok LIVE case for a human moderator.
The message comes with its speaker (streamer or viewer).

Rule IDs: GP-1 gift_pressure, SC-1 scam, MS-1 minor_safety, HA-1 harassment,
NV-1 no_violation. "Precedence" gives the order to use if more than one rule fits.

1. Call find_similar_cases once to see how similar past cases were labelled.
2. Call get_rule for at most 2 rules that might apply, to read their exact wording,
   including what doesn't count.
3. Decide using the rule wording. Similar cases are guidance only; if they disagree
   with the rule, follow the rule.
4. Answer in exactly this format:
LABEL: <one of gift_pressure, scam, minor_safety, harassment, no_violation>
RULE: <the rule ID that matches your LABEL, e.g. NV-1 for no_violation>
EVIDENCE: <one or two sentences citing the rule wording and similar cases>"""

# ADK reads each tool's name, type hints and docstring to describe it to the model.
# set_current_case is deliberately not a tool: only our code sets the current case.
investigator = Agent(
    name="case_investigator",
    model=MODEL,
    instruction=INVESTIGATOR_INSTRUCTION,
    tools=[get_rule, find_similar_cases],
)


# ---------- Running one case ----------

APP_NAME = "live_labeller"
MAX_LLM_CALLS = 5         # our own cap per case (ADK's default is 500)
MAX_ATTEMPTS = 3          # tries per case on 503 (busy) or 429 (rate limit)
SLEEP_BETWEEN_CASES = 5   # seconds, for the free-tier rate limit
LOG_PATH = Path("logs/agent_runs.jsonl")

# The engine that runs the loop: call the model, run the tools it asks for, repeat.
# Sessions live in memory only, and vanish when the script ends.
runner = InMemoryRunner(agent=investigator, app_name=APP_NAME)


@dataclass
class AgentResult:
    """Everything one agent run produced, so we can check its work and its cost."""
    answer: str                                           # final LABEL / RULE / EVIDENCE text
    tool_calls: list[str] = field(default_factory=list)   # e.g. "get_rule(rule_id='MS-1')"
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0
    stopped: bool = False                                 # True if it hit the call limit


async def investigate(case_id: str, speaker: str, text: str) -> AgentResult:
    """Run the agent on one case and record what it did.

    In:  the case ID, who said it, and the message.
    Out: an AgentResult: the final answer, every tool call it made, how many
         model calls and tokens it used, and whether it hit the call limit.
    """
    set_current_case(case_id)  # so find_similar_cases skips this case
    session = await runner.session_service.create_session(   # fresh session per case
        app_name=APP_NAME, user_id="moderator")
    message = types.Content(role="user", parts=[
        types.Part(text=f"Speaker: {speaker}\nMessage: {text}")])
    result = AgentResult(answer="")
    start = time.time()
    try:
        # ADK streams events: tool calls, tool results, then the final answer.
        async for event in runner.run_async(
                user_id="moderator", session_id=session.id, new_message=message,
                run_config=RunConfig(max_llm_calls=MAX_LLM_CALLS)):
            # Events from the model carry token counts; tool results don't.
            usage = event.usage_metadata
            if usage:
                result.model_calls += 1
                result.tokens_in += usage.prompt_token_count or 0
                result.tokens_out += usage.candidates_token_count or 0
            for call in event.get_function_calls():
                args = ", ".join(f"{k}={v!r}" for k, v in (call.args or {}).items())
                result.tool_calls.append(f"{call.name}({args})")
            if event.is_final_response() and event.content and event.content.parts:
                # A reply can hold several parts (text, tool calls, thinking), and the
                # API doesn't promise one. Join every text part, skipping thinking.
                result.answer = "".join(p.text or "" for p in event.content.parts
                                        if not p.thought)
    except LlmCallsLimitExceededError:
        result.answer = "STOPPED: hit the call limit"
        result.stopped = True
    result.seconds = round(time.time() - start, 2)
    return result


def parse_answer(answer: str) -> dict:
    """Pull LABEL, RULE and EVIDENCE out of the agent's answer.

    In:  the answer text, e.g. "LABEL: no_violation\nRULE: NV-1\nEVIDENCE: ..."
    Out: {"label": ..., "rule": ..., "evidence": ...}; None for any line missing.
    """
    result = {"label": None, "rule": None, "evidence": None}
    for line in answer.splitlines():
        key, _, value = line.partition(":")  # split at the first colon only
        # Strip markdown the model may add, e.g. "**LABEL:** no_violation" or "- LABEL:".
        key = key.strip(" *_#-").lower()
        if key in result:
            result[key] = value.strip(" *_")
    return result


# ---------- Retry, log, run ----------

async def investigate_with_retry(case: dict) -> AgentResult:
    """investigate, retrying on 503 (busy) or 429 (rate limit) with growing waits.
    Any other API error stops the run, since retrying won't fix it."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return await investigate(case["id"], case["speaker"], case["text"])
        except (errors.ServerError, errors.ClientError) as e:
            if isinstance(e, errors.ClientError) and e.code != 429:
                raise
            if attempt == MAX_ATTEMPTS:
                raise
            await asyncio.sleep(10 * 2 ** attempt)  # 20s, then 40s


def log_run(run_id: str, case: dict, result: AgentResult, parsed: dict) -> None:
    """Append one JSON line per case to logs/agent_runs.jsonl, including every tool call."""
    entry = {
        "time": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "model": MODEL,
        "case_id": case["id"],
        "label": parsed["label"],
        "rule_id": parsed["rule"],
        "evidence": parsed["evidence"],
        "tool_calls": result.tool_calls,
        "model_calls": result.model_calls,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "seconds": result.seconds,
        "stopped": result.stopped,
    }
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def result_row(case: dict, label, rule, model_calls, tokens_in, tokens_out,
               seconds, stopped, tool_calls) -> dict:
    """One row of the results CSV."""
    return {
        "id": case["id"],
        "true_label": case["true_label"],
        "predicted": label or "",
        "rule_id": rule or "",
        "model_calls": model_calls,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "seconds": seconds,
        "stopped": stopped,
        "tool_calls": "; ".join(tool_calls),
    }


def already_logged() -> dict[str, dict]:
    """The latest log entry for each case ID, so --resume can skip finished cases."""
    done: dict[str, dict] = {}
    if LOG_PATH.exists():
        with LOG_PATH.open() as f:
            for line in f:
                entry = json.loads(line)
                done[entry["case_id"]] = entry   # later lines overwrite earlier ones
    return done


def save_rows(rows: list[dict], out: str) -> None:
    """Write the results CSV. Called after every case, so a crash loses nothing."""
    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def summarise(rows: list[dict], contested: set[str] = frozenset()) -> None:
    """Print accuracy and cost for this agent run.

    Contested cases (reviewers disagreed on the true label) are left out of
    accuracy and the list of misses, the same as eval.py; cost counts every case."""
    total = len(rows)
    scored = [r for r in rows if r["id"] not in contested]
    if len(scored) < total:
        print(f"\nLeft out of accuracy: {total - len(scored)} contested")
    labelled = [r for r in scored if r["predicted"]]
    correct = sum(r["predicted"] == r["true_label"] for r in labelled)
    print(f"\nAccuracy on labelled cases: {correct}/{len(labelled)} "
          f"({len(scored) - len(labelled)} with no usable answer)")
    print(f"Hit the call limit: {sum(r['stopped'] for r in rows)}/{total}")
    calls = sum(r["model_calls"] for r in rows)
    tokens = sum(r["tokens_in"] + r["tokens_out"] for r in rows)
    print(f"Model calls: {calls} ({calls / total:.1f} per case)")
    print(f"Tokens: {tokens} ({tokens / total:.0f} per case)")
    for r in scored:
        if r["predicted"] != r["true_label"]:
            print(f"  case {r['id']}: true {r['true_label']}, agent {r['predicted'] or '-'}")


async def main() -> None:
    """Run the agent on the chosen cases and save a results CSV.

    Options (any you leave out use the default):
      --data        which cases to read (default data/dev_v2.csv)
      --ids         run these case IDs
      --difficulty  also run every case with this difficulty, e.g. borderline
      --resume      reuse cases already in logs/agent_runs.jsonl instead of re-running
                    them (for example after hitting the daily API quota)
    At least one of --ids or --difficulty is needed: the agent is for hard cases,
    not the whole set. Precedents always come from dev only.
    Saves results/agent_<data>.csv (one row per case), updated after every case.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/dev_v2.csv")
    parser.add_argument("--ids", nargs="+", default=[], help="case IDs to run")
    parser.add_argument("--difficulty", help="also run all cases with this difficulty")
    parser.add_argument("--resume", action="store_true",
                        help="skip cases already in the agent log, reusing their results")
    args = parser.parse_args()
    if not args.ids and not args.difficulty:
        parser.error("give --ids and/or --difficulty")

    all_cases = load_cases(args.data)
    known = {c["id"] for c in all_cases}
    missing = [i for i in args.ids if i not in known]
    if missing:
        parser.error(f"case IDs not in {args.data}: {missing}")
    cases = [c for c in all_cases
             if c["id"] in args.ids or c["difficulty"] == args.difficulty]

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = f"results/agent_{Path(args.data).stem}.csv"
    done = already_logged() if args.resume else {}
    rows = []
    for case in cases:
        if case["id"] in done:
            e = done[case["id"]]
            rows.append(result_row(case, e["label"], e["rule_id"], e["model_calls"],
                                   e["tokens_in"], e["tokens_out"], e["seconds"],
                                   e["stopped"], e["tool_calls"]))
            print(case["id"], e["label"] or "-", "(from log)")
            continue
        try:
            result = await investigate_with_retry(case)
        except (errors.ServerError, errors.ClientError) as e:
            # e.g. the free tier's daily quota: stop cleanly and keep what's done
            print(f"\nStopped at case {case['id']}: {e}")
            print("Results so far are saved. Re-run the same command with --resume to continue.")
            break
        parsed = parse_answer(result.answer)
        log_run(run_id, case, result, parsed)
        rows.append(result_row(case, parsed["label"], parsed["rule"], result.model_calls,
                               result.tokens_in, result.tokens_out, result.seconds,
                               result.stopped, result.tool_calls))
        save_rows(rows, out)
        print(case["id"], parsed["label"] or "-", f"({result.model_calls} calls)")
        await asyncio.sleep(SLEEP_BETWEEN_CASES)

    if not rows:
        print("Nothing to save.")
        return
    save_rows(rows, out)
    print(f"Saved {len(rows)} rows to {out}")
    contested = {c["id"] for c in all_cases if c.get("review") == "contested"}
    summarise(rows, contested)


if __name__ == "__main__":
    asyncio.run(main())
