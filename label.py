from pathlib import Path
from enum import Enum
from pydantic import BaseModel
from google import genai
from google.genai import types
from typing import Literal

class Label(str, Enum):
    gift_pressure = "gift_pressure"
    scam = "scam"
    minor_safety = "minor_safety"
    harassment = "harassment"
    no_violation = "no_violation"

class Verdict(BaseModel):
    rule_id: Literal["GP-1", "SC-1", "MS-1", "HA-1", "NV-1"]
    label: Label
    reason: str
    confidence: float

POLICY = Path("policy/v1.md").read_text()

INSTRUCTIONS = f"""You label TikTok LIVE messages with exactly one category, using the policy below.
{POLICY}
Give the ID of the rule you applied, a one-sentence reason, and a confidence from 0 to 1."""

client = genai.Client()


