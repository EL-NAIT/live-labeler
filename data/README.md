# Data

## Files

| File | What it is |
|---|---|
| `cases_v1.csv` | The original 20 cases, used by the baseline and policy v1 runs. |
| `cases_100_moderate.csv` | The first test set: the original 20 (IDs 1–20) plus 80 new cases (IDs 21–100), with every label reviewed. |
| `cases_100_hard.csv` | 100 harder cases (IDs 101–200): borderline or realistic, based on patterns from public reports of TikTok LIVE tactics, with every message written fresh. Each note names the policy v2 clause that decides it. |
| `review_100_hard.csv` | A blind second review of the hard cases: the reviewer saw only the policy, the speaker and the message, never my labels. |
| `dev_v2.csv`, `heldout_v2.csv` | The split: 81 + 19 from the first set (`split.py`), plus 81 + 19 from the hard set (`split_hard.py`), each about 20% per label held out, seed 42. |

IDs 1–20 were used to tune the first prompts, so a model may score better on them than on the rest.

## Columns in `cases_100_moderate.csv`

| Column | Meaning | Values |
|---|---|---|
| `id` | Case number | 1–100 |
| `text` | The message, as said on stream or typed in chat. The only column sent to the model. | Free text, including Singlish, Malay and Indonesian |
| `true_label` | The correct label: the ground truth | `gift_pressure`, `scam`, `minor_safety`, `harassment`, `no_violation` |
| `rule_id` | The policy rule that decides the label (see `policy/`) | `GP-1`, `SC-1`, `MS-1`, `HA-1`, `NV-1` |
| `speaker` | Who said it. Some rules depend on this; for example, gift pressure only applies to the streamer. | `streamer`, `viewer` |
| `difficulty` | How hard the case is | `clear`; `tricky` (the policy decides it, but surface words point the wrong way); `borderline` (reasonable people could disagree) |
| `note` | Why the case has its label, or what it tests. For humans only, never sent to the model. | Free text |
| `review` | How the label was checked (in `dev_v2.csv`, `heldout_v2.csv` and `cases_100_hard.csv`) | `reviewed` (first set, reviewer saw the labels), `agreed` (hard set, every blind reviewer matched), `contested` (a blind reviewer disagreed or was unsure: leave out of accuracy), `relabelled` (label changed by a policy decision after review) |

## Review of the hard set

Two blind reviews; neither reviewer saw my labels.

- **AI reviewer, all 100 cases:** agreed on 99 (Cohen's kappa 0.99). Both of us are AI models from the same family, so this is likely higher than two people would get.
- **Human reviewer (Tianle), the 20 borderline cases:** agreed on 12 of the 18 he labelled (kappa 0.55, moderate), and was unsure on 2. Five of the 20 (131, 132, 142, 151, 191) had been discussed before he labelled them, so they weren't fully blind (`human_blind` = no).

A case is `contested` if any reviewer disagreed or was unsure: 9 cases (131, 132, 144, 151, 165, 167, 171, 191, 200). They stay in the files but are left out of accuracy. Most disagreements are the policy text versus intent: a charity PayNow link (132) and a signed polaroid for the top gifter (131) are scams by the wording but not by intent; a 13-year-old viewer (191) isn't covered by MS-1 at all.

## Label counts

Each set of 100 has 16 each of `gift_pressure`, `scam`, `minor_safety` and `harassment`, and 36 `no_violation`, so 200 in total: 32 each, plus 72 `no_violation`. After the Sunday relabel (case 102, gift_pressure → no_violation, `review` = `relabelled`: a perk for gifters isn't pressure), that's 31 `gift_pressure` and 73 `no_violation`. Most real streams break no rule, and the `no_violation` cases catch false alarms.
