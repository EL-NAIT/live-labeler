# LIVE case triage

Labels TikTok LIVE messages against a written policy with Gemini, then routes each case to auto-label, human review or escalation.

## Setup

```
python -m venv .venv && source .venv/bin/activate
pip install google-genai pydantic
export GEMINI_API_KEY=your-key
```

## Run

```
python workflow_v2.py                       # policy v2 on data/dev.csv, all cases
python workflow_v2.py --limit 5             # quick test on the first 5 cases
python workflow_v2.py --policy v1           # compare against the old policy
python workflow_v2.py --data data/heldout.csv
```

| Flag | Meaning | Default |
|---|---|---|
| `--policy` | Policy file to use: `v2` reads `policy/v2.md` | `v2` |
| `--data` | CSV of cases to run | `data/dev.csv` |
| `--limit` | Only run the first N cases | all |

## Output

- `results/wf2_policy-<policy>_<data>.csv`: one row per case (true label, predicted label, rule, confidence, route, error)
- `logs/runs.jsonl`: one line per model call (route, attempts, time taken, tokens)

## Files

- `policy/`: the policies the model applies (`v1.md`, `v2.md`)
- `data/`: test cases; see `data/README.md`
- `DECISIONS.md`: why each design choice was made
