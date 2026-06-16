"""Types for org_prompt_config rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class OrgPromptConfigRow:
    org_id: str
    answer_system: str
    user_template: str
    mcp_instructions: str
    rerank_instruction: str
    context_profile: str
    updated_at: datetime | None
