"""The answer format: what Gemini must reply with.

workflow_v2.py passes Verdict as the response schema, so every reply has exactly
these four fields, and the label and rule ID can only be one of the allowed values.
The schema guarantees the shape of an answer, not that it's correct.
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel


class Label(str, Enum):
    """The only five labels allowed."""
    gift_pressure = "gift_pressure"
    scam = "scam"
    minor_safety = "minor_safety"
    harassment = "harassment"
    no_violation = "no_violation"


class Verdict(BaseModel):
    """One answer: the rule applied, the label, a one-sentence reason, and a confidence."""
    rule_id: Literal["GP-1", "SC-1", "MS-1", "HA-1", "NV-1"]
    label: Label
    reason: str
    confidence: float
