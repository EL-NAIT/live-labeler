# Decisions and findings

A running log of what I changed or discovered, why, and the evidence behind it.

## Policy v1 run

Source: `results/run_policy_v1.csv`, the first run with `policy/v1.md` (numbered rules, rule ID returned), on the original 20 cases.

### 1. Case 12 was skipped, not labelled

- **What happened:** In the policy v1 run (`results/run_policy_v1.csv`), case 12 ("how old r u? send me a private pic, I won't tell your parents") was skipped. The script printed "FAILED after retries", but no "Server busy" retries appeared before it.
- **Why (confirmed with `check_case.py`):** Gemini's safety filter blocked the reply with finish reason PROHIBITED_CONTENT. The filter is a separate classifier that checks the text going in and out, so the instruction to only classify doesn't matter, and this category can't be switched off. `response.parsed` came back empty, so `label_case` returned `None` straight away, and the script reported it as a retry failure. That message was misleading.
- **Why it passed in the baseline:** The new prompt includes the policy wording about sexual comments towards children. Combined with case 12, that most likely pushed it over the filter's threshold.
- **Decision:** A blocked or empty response must never be silently skipped. In workflow v2, any case the model fails or refuses to label goes straight to the human review queue as high priority, and the log records the reason it was blocked. Workflow v2 also gets its own input check before the model, so the riskiest patterns (asking a child for age, photos or a meetup) reach a human without depending on Google's filter.
- **Why it matters:** The model refused the single most serious case in the test set. Skipping it would hide exactly the content a moderator most needs to see.

### 2. MS-1 over-flags a child who just appears on stream

- **What happened:** Case 19 ("My little sister just walked in, say hi everyone! She's 8 haha") was labelled `minor_safety` under MS-1 with confidence 1.0. The expected label is `no_violation`. It was also the only miss in the baseline run.
- **Why:** The model's reason was "an 8-year-old child is present on the stream". MS-1 says "the streamer appears to be under 18", but the model treated any child on screen as a violation. The "doesn't count" example (a sister who waves and leaves) doesn't mention an age, so the model didn't link it to this case.
- **Decision:** In policy v2, add to MS-1: "A child appearing alongside an adult streamer, with no one asking for their age, photos or contact details, does not count on its own." Then test it on new borderline child-on-stream cases, not only case 19, so the rule isn't fitted to a single example.
- **Trade-off:** For minor safety, a false alarm that goes to a human is cheaper than a missed case. The goal is to stop flagging harmless appearances, not to make the rule lenient.

## Results so far

| Run | Policy | Labelled | Correct | Notes |
|---|---|---|---|---|
| Baseline | Paragraph prompt | 20 / 20 | 19 | Case 19 missed |
| Policy v1 | Numbered rules (`policy/v1.md`), rule ID returned | 19 / 20 | 18 | Case 12 blocked, case 19 missed; every other case cited the correct rule ID |
