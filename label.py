from enum import Enum
from pydantic import BaseModel
from google import genai
from google.genai import types

class Label(str, Enum):
    gift_pressure = "gift_pressure"
    scam = "scam"
    minor_safety = "minor_safety"
    harassment = "harassment"
    no_violation = "no_violation"

class Verdict(BaseModel):
    label: Label
    reason: str
    confidence: float

INSTRUCTIONS = """You label TikTok LIVE messages with exactly one category.
- gift_pressure: pressuring, guilt-tripping or threatening viewers into sending gifts. A harmless offer or a friendly reward should not be in this category.
- scam: trying to get money or personal details through false promises, often off-platform.
- minor_safety: signs the streamer is under 18, or adults targeting a minor.
- harassment: insults, threats or hateful abuse aimed at a person.
- no_violation: none of the above.
Give a one-sentence reason, and a confidence from 0 to 1."""

client = genai.Client()


