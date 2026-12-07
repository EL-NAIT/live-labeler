import csv
import time
from google.genai import types
from google.genai import errors
from google import genai

from common import MODEL, build_instructions
from label import Verdict

# The original v1 script: policy v1, data/cases_v1.csv (the first 20 cases).
client = genai.Client()
INSTRUCTIONS = build_instructions("v1")

with open("data/cases_v1.csv", newline="") as f:
    cases = list(csv.DictReader(f))



def label_case(text, retries=5):
    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=text,
                config=types.GenerateContentConfig(
                    system_instruction=INSTRUCTIONS,
                    response_mime_type="application/json",
                    response_schema=Verdict,
                ),
            )
            return response.parsed
        except (errors.ServerError, errors.ClientError) as e:
            if isinstance(e, errors.ClientError) and e.code != 429:
                raise
            wait = 10 * (2 ** attempt)
            print(f"  Server busy, retrying in {wait}s...")
            time.sleep(wait)
    return None


results = []
for case in cases:
    verdict = label_case(case["text"])
    if verdict is None:
        print(case["id"], "FAILED after retries, skipping")
        continue    
    results.append({
        "id": case["id"],
        "text": case["text"],
        "true_label": case["true_label"],
        "predicted": verdict.label.value,
        "rule_id": verdict.rule_id,
        "confidence": verdict.confidence,
        "reason": verdict.reason,
    })
    print(case["id"], case["true_label"], "->", verdict.label.value)
    time.sleep(5)

with open("results/wf1_policy-v1_cases_v1.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)

correct = sum(r["true_label"] == r["predicted"] for r in results)
print(f"Accuracy: {correct}/{len(results)}")
