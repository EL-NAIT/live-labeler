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

## Policy v2

Source: `policy/v2.md`, written after an independent review of the 100-case test set against policy v1.

### 3. Added a precedence order

- **What happened:** The test set review found cases that fit more than one rule, and v1 didn't say which one wins.
- **Why:** Each case gets exactly one label, so the model needs a tie-breaker. Precedence doesn't pick the "more accurate" label, since both fit. It picks the more serious one, so the worst harm reaches a human first.
- **Decision:** Precedence is MS-1, then SC-1, then HA-1, then GP-1.

### 4. Narrowed the gift-shaming carve-out

- **What happened:** Insults like "stingy" or "cheapskates" are name-calling, so under the precedence order they'd become harassment. Even GP-1's own example would flip. A first fix sent all insults about not gifting to GP-1, but that downgrades real abuse to a less serious label whenever it mentions gifts, which contradicts the reason for precedence.
- **Why:** For mild name-calling, the real harm is pressure to pay, so GP-1 is the right label and points to the right fix. Serious harm should never be downgraded just because it's about gifting.
- **Decision:** Mild name-calling about not gifting is GP-1, written into GP-1's rule and HA-1's "Doesn't count". Slurs, threats or hateful abuse stay HA-1, even when they're about gifting.

### 5. Narrowed SC-1 to real payoffs

- **What happened:** v1 said "asks viewers for money, gifts or personal details in return for a promised payoff". Harmless lines like "5 roses gets a shout-out" fit that wording exactly (cases 2, 5, 20, 35, 37), so a model following the rule faithfully would call them scams. v1 also only covered the streamer, but scammers are often viewers in chat.
- **Why:** A shout-out isn't a real payoff. Scams promise money or something of real value, like cash, prizes or investment returns.
- **Decision:** The payoff must be money or something of real value. Shout-outs or thank-yous for gifts, gift goals, normal TikTok Shop selling and free giveaways with no fee don't count. The rule covers anyone on stream or in chat, and moving off-platform only counts when it's to pay or share personal details.

### 6. Clarified MS-1

- **What happened:** Case 19 was flagged just because a child appeared on stream. Streamers also rarely state their age outright; they mention their school level instead. And v1 only covered comments about a child, not what an adult does to a child on camera.
- **Why:** A child's presence is neutral; what happens around them is what matters. School levels are how minors actually reveal their age.
- **Decision:**
  - A child simply appearing with an adult streamer doesn't count, unless something in the rule happens.
  - Stating an age under 18, or a school level such as primary school, PSLE, Sec 1 to 4, darjah or SMP, counts as a sign of under 18.
  - An adult treating a child in a sexualised way, or harming or mistreating them on camera, is covered.
  - The example was swapped so it doesn't copy a test case, because copied examples inflate scores.
- **Watch for:** This wording may trigger Gemini's safety filter on more child-related cases, as happened with case 12. Count any blocked cases in the v2 run rather than weakening the rule.

## Results so far

| Run | Policy | Labelled | Correct | Notes |
|---|---|---|---|---|
| Baseline | Paragraph prompt | 20 / 20 | 19 | Case 19 missed |
| Policy v1 | Numbered rules (`policy/v1.md`), rule ID returned | 19 / 20 | 18 | Case 12 blocked, case 19 missed; every other case cited the correct rule ID |
