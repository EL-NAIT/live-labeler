# LIVE case triage

Labels TikTok LIVE messages against a written policy with Gemini, decides which labels a human must check, and measures honestly where it goes wrong.

Five labels, one rule each: gift pressure (`GP-1`), scam (`SC-1`), minor safety (`MS-1`), harassment (`HA-1`) and no violation (`NV-1`). The rules, examples, "doesn't count" examples and precedence order are in `policy/`.

## How the pieces fit

```
policy/v3.md ─┐
              ├─> workflow_v2.py ──> results/wf2_policy-<p>_<data>.csv ──┬─> eval.py      (how good is it?)
data/dev_v2.csv ─┘        │              logs/runs.jsonl                     └─> compare.py   (is the agent worth it?)
                       └─ unsure cases ─> agent.py ──> results/agent_<data>.csv ──┘
data/dev_v2.csv ──> qa_sampler.py ──> results/qa_queue.csv                         (how would QA check it?)
```

## Setup

```
python -m venv .venv && source .venv/bin/activate
pip install google-genai pydantic google-adk sentence-transformers
export GEMINI_API_KEY=your-key        # needed by workflow_v2.py, agent.py, run.py
```

`eval.py`, `compare.py`, `qa_sampler.py` and the split scripts make no API calls and need no key.

## The scripts

### `workflow_v2.py`: the main pipeline

**Why:** every case needs the same steps, so a fixed workflow is cheap, predictable and testable.
**What it does, per case:** sends the message and its speaker to Gemini with the policy as the system instruction; the reply must fit `Verdict` (rule ID, label, reason, confidence). Retries on 503/429. Routes the case: `escalate` (no answer, e.g. blocked by the safety filter), `human_review` (confidence below the threshold: 0.99, or 1.0 for minor safety), or `auto_label`. Logs every call, saves a results CSV and prints a summary.

```
python workflow_v2.py --policy v3                         # policy v3 on the dev set
python workflow_v2.py --policy v3 --limit 5               # quick test, first 5 cases
python workflow_v2.py --policy v3 --data data/heldout_v2.csv # the one held-out run
```

| Flag | Meaning | Default |
|---|---|---|
| `--policy` | Policy file: `v3` reads `policy/v3.md` | `v2` |
| `--data` | CSV of cases | `data/dev_v2.csv` |
| `--limit` | Only the first N cases | all |

**Output:** `results/wf2_policy-<policy>_<data>.csv` (one row per case: true label, prediction, rule, confidence, route, error) and `logs/runs.jsonl` (one line per call: route, label, confidence, error, attempts, seconds, tokens in and out). The printed accuracy includes contested cases; quote `eval.py` instead.

### `eval.py`: grade a run

**Why:** one accuracy number hides which labels fail, whether confidence can be trusted, and which cases a change broke.
**What it prints:** accuracy (contested and blocked cases left out), precision / recall / F1 per label, a confusion table, accuracy by difficulty, calibration (accuracy at each confidence level, and what each auto-label threshold would let through unseen), and with `--against` a case-by-case regression: which cases were fixed and which broke. True labels are read from the data file, so relabels apply to old runs too.

```
python eval.py --results results/wf2_policy-v3_dev_v2.csv
python eval.py --results results/wf2_policy-v3_dev_v2.csv --against results/wf2_policy-v2_dev_v2.csv
python eval.py --results results/wf2_policy-v3_heldout_v2.csv --data data/heldout_v2.csv
```

Flags: `--results` (default the v2 dev run), `--data` (default `data/dev_v2.csv`), `--against` (another run to compare), `--include-contested`.

### `agent.py`: investigate hard cases (Google ADK)

**Why:** for an unsure case, the next step depends on what you find, which is what an agent is for.
**What it does:** an ADK agent with two read-only tools, `get_rule` (exact policy text) and `find_similar_cases` (the 3 closest dev cases by meaning, from a local multilingual embedding model; never the case itself). Capped at 5 model calls, a fresh session per case, and it only recommends. Logs every tool call and its token cost, saves after every case, and `--resume` skips cases already logged (e.g. after hitting the daily quota). Uses policy v2 (`AGENT_POLICY`).

```
python agent.py --ids 19                                   # one case
python agent.py --difficulty borderline --ids 19 74 --resume
```

Flags: `--data`, `--ids`, `--difficulty` (at least one of `--ids` / `--difficulty`), `--resume`.
**Output:** `results/agent_<data>.csv`, `logs/agent_runs.jsonl`.

### `compare.py`: is the agent worth it?

**Why:** an agent costs more, so it has to earn its place on the same cases.
**What it prints:** workflow against agent on the cases both ran, with correct counts, tokens (and the multiple), and every case where they differ, in groups: borderline, the workflow's misses (biased towards the agent, so shown separately), and the cases the workflow itself is unsure about (the fair test). Contested cases are left out. No flags; reads the v2 dev run and `results/agent_dev_v2.csv`.

```
python compare.py
```

### `qa_sampler.py`: how QA would check the labels

**Why:** in production nobody knows the true label, so quality is estimated from a re-checked sample.
**What it does:** simulates moderators labelling the dev cases with about 10% mistakes (more on hard cases), samples cases to re-check grouped by the moderator's label with minor safety oversampled, estimates the overall error rate weighted back to real shares, plus a 95% confidence interval on the sample rate, and counts the errors found by cause. Root causes are assigned from difficulty as a stand-in; a real reviewer would tag them.

```
python qa_sampler.py                    # re-check 40 cases
python qa_sampler.py --sample 100 --seed 7
```

**Output:** `results/qa_queue.csv` (the re-check queue).

### Data and setup scripts

- `split.py`: made the original 81 dev / 19 held-out split (stratified by label, seed 42). It now writes `dev_v1.csv` / `heldout_v1.csv`, so re-running it can't overwrite the v2 split in use.
- `split_hard.py`: split the 100 hard cases the same way and added them, making the v2 split `dev_v2.csv` / `heldout_v2.csv` (162 / 38). Refuses to add them twice.
- `run.py`: the original v1 script (policy v1, first 20 cases). It silently skipped blocked case 12, which is why workflow v2 escalates blocked cases.

### Shared code

- `common.py`: model name, the 5 labels, routing thresholds, policy and CSV loading, and the system instruction. No API calls; every script imports from here, so values can't drift apart.
- `label.py`: the answer format (`Label`, `Verdict`). The schema guarantees the shape of an answer, not that it's correct.

## Other files

- `policy/`: `v1.md`, `v2.md`, `v3.md` (v3 is from error analysis: clearer gift pressure, scam and minor-safety wording)
- `data/`: test cases, reviews and the split; see `data/README.md`
- `DECISIONS.md`: why each design choice was made

## Results (contested cases left out)

- **Held-out, policy v3 (run once, never used for tuning): 34/35 correct (97.1%; 95% confidence interval for accuracy about 92% to 100%).** The one miss: a scam warning ("never give anyone your OTP") labelled scam at confidence 1.0. One minor-safety case was blocked by Gemini's safety filter and escalated to a human, as designed.
- Dev: policy v1 144/154, v2 147/154, v3 152/154. v2 against v1: fixed 5, broke 2; v3 against v2: fixed 5, broke 0. v3's wording came from dev errors, so its dev score is optimistic.
- Calibration: auto-labelling at 0.99 sends 18% of cases to humans and nearly halves unseen mistakes (7 to 4), on policy v2.
- Agent against workflow on the workflow's 29 unsure cases: agent 22 vs workflow 25 correct at 1.9x the tokens, so it isn't used as an automatic second pass.
- Blind review: AI reviewer against the answer key kappa 0.99 (all 100 hard cases); human reviewer against the answer key 0.55 (the 20 borderline cases), so 9 contested cases are left out of scoring.

## Limitations and next steps

- The held-out set is small (35 scored cases), so its interval is wide.
- The model's one-sentence reason isn't logged yet; it would help root-cause work.
- Next: policy as structured data (YAML) that builds the prompt and reviewer guide, an MCP server for the policy lookup, tests.
