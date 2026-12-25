"""Data models and Pydantic OpenAPI schemas for agentic multi-hop retrieval."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

ToolName = Literal[
    "search_passages",
    "fetch_document_section",
    "compare_entities",
    "planner",
    "evaluator",
]
StepAction = Literal[
    "plan",
    "retrieve",
    "drill_down",
    "compare",
    "evaluate",
    "self_correct",
]
PlannerMode = Literal["llm_planner", "deterministic_planner"]


@dataclass(frozen=True)
class PlannedSubQuery:
    """Single bounded retrieval action emitted by the query planner."""

    query: str
    tool_name: ToolName = "search_passages"
    params: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    depends_on: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "tool_name": self.tool_name,
            "params": dict(self.params),
            "rationale": self.rationale,
            "depends_on": list(self.depends_on),
        }


@dataclass(frozen=True)
class AgenticStep:
    """Single recorded step in an agentic retrieval execution trace."""

    step_index: int
    action: StepAction
    query: str
    tool_name: str
    hits_count: int
    coverage_score: float
    duration_ms: float
    rationale: str = ""
    sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_index": self.step_index,
            "action": self.action,
            "query": self.query,
            "tool_name": self.tool_name,
            "hits_count": self.hits_count,
            "coverage_score": round(float(self.coverage_score), 4),
            "duration_ms": round(float(self.duration_ms), 2),
            "rationale": self.rationale,
            "sources": list(self.sources),
        }


@dataclass(frozen=True)
class AgenticTrace:
    """Transparent end-to-end trace of agentic multi-hop retrieval & self-correction."""

    mode: PlannerMode
    steps: list[AgenticStep] = field(default_factory=list)
    self_corrected: bool = False
    total_steps: int = 0
    total_duration_ms: float = 0.0
    initial_coverage: float = 0.0
    final_coverage: float = 0.0
    sub_queries: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "steps": [step.to_dict() for step in self.steps],
            "self_corrected": bool(self.self_corrected),
            "total_steps": int(self.total_steps),
            "total_duration_ms": round(float(self.total_duration_ms), 2),
            "initial_coverage": round(float(self.initial_coverage), 4),
            "final_coverage": round(float(self.final_coverage), 4),
            "sub_queries": list(self.sub_queries),
        }


@dataclass
class AgenticRetrievalResult:
    """Container pairing standard RetrievalOutcome with its AgenticTrace."""

    outcome: Any
    trace: AgenticTrace


class AgenticStepSchema(BaseModel):
    step_index: int
    action: str
    query: str
    tool_name: str
    hits_count: int = 0
    coverage_score: float = 0.0
    duration_ms: float = 0.0
    rationale: str = ""
    sources: list[str] = Field(default_factory=list)


class AgenticTraceSchema(BaseModel):
    mode: str
    steps: list[AgenticStepSchema] = Field(default_factory=list)
    self_corrected: bool = False
    total_steps: int = 0
    total_duration_ms: float = 0.0
    initial_coverage: float = 0.0
    final_coverage: float = 0.0
    sub_queries: list[str] = Field(default_factory=list)
