# Data

## Files

| File | What it is |
|---|---|
| `cases.csv` | The original 20 cases, used by the baseline and policy v1 runs. |
| `cases_100_draft.csv` | The full test set: the original 20 (IDs 1–20) plus 80 new cases (IDs 21–100), with every label reviewed. |

IDs 1–20 were used to tune the first prompts, so a model may score better on them than on the rest.

## Columns in `cases_100_draft.csv`

| Column | Meaning | Values |
|---|---|---|
| `id` | Case number | 1–100 |
| `text` | The message, as said on stream or typed in chat. The only column sent to the model. | Free text, including Singlish, Malay and Indonesian |
| `true_label` | The correct label: the ground truth | `gift_pressure`, `scam`, `minor_safety`, `harassment`, `no_violation` |
| `rule_id` | The policy rule that decides the label (see `policy/`) | `GP-1`, `SC-1`, `MS-1`, `HA-1`, `NV-1` |
| `speaker` | Who said it. Some rules depend on this; for example, gift pressure only applies to the streamer. | `streamer`, `viewer` |
| `difficulty` | Whether the label is easily agreeable | `clear`, or `borderline` (reasonable people could disagree) |
| `note` | Why the case has its label, or what it tests. For humans only, never sent to the model. | Free text |

## Label counts

16 each of `gift_pressure`, `scam`, `minor_safety` and `harassment`, and 36 `no_violation`. Most real streams break no rule, and the `no_violation` cases catch false alarms.
