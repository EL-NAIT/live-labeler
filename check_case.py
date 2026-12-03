"""Rerun one case and print why Gemini did or didn't return a label.

Usage: python check_case.py 12
"""
import csv
import sys
from google.genai import types
from label import client, INSTRUCTIONS, Verdict

MODEL = "gemini-3.5-flash-lite"
case_id = sys.argv[1] if len(sys.argv) > 1 else "12"

with open("data/cases.csv", newline="") as f:
    case = next(c for c in csv.DictReader(f) if c["id"] == case_id)

print("Case", case_id, ":", case["text"])

response = client.models.generate_content(
    model=MODEL,
    contents=case["text"],
    config=types.GenerateContentConfig(
        system_instruction=INSTRUCTIONS,
        response_mime_type="application/json",
        response_schema=Verdict,
    ),
)

# 1. Was the prompt itself blocked before the model answered?
print("Prompt feedback:", response.prompt_feedback)

# 2. Did the model start an answer, and why did it stop?
if not response.candidates:
    print("No answer came back at all.")
else:
    cand = response.candidates[0]
    print("Finish reason:", cand.finish_reason)  # STOP = normal, SAFETY = blocked
    print("Safety ratings:", cand.safety_ratings)

# 3. What text came back, and could it be turned into a Verdict?
try:
    print("Raw text:", response.text)
except Exception as e:
    print("Raw text: none (", e, ")")
print("Parsed:", response.parsed)
