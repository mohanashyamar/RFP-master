"""Pydantic v2 schemas and error envelope for OpenAI-compatible RAG endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


class OpenAIErrorDetail(BaseModel):
    message: str
    type: str
    param: str | None = None
    code: str | None = None


class OpenAIErrorEnvelope(BaseModel):
    error: OpenAIErrorDetail


class OpenAIChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None


class OpenAIRagOptions(BaseModel):
    project_id: str | None = Field(default=None, max_length=128)
    top_k: int | None = Field(default=None, ge=1, le=20)
    include_citations: bool = True
    filters: dict[str, Any] | None = None
    search_mode: str | None = Field(default=None, max_length=32)
    agentic: bool = False
    agentic_max_steps: int = Field(default=3, ge=1, le=4)


class OpenAIChatCompletionRequest(BaseModel):
    model: str = Field(..., min_length=1, max_length=256)
    messages: list[OpenAIChatMessage] = Field(..., min_length=1)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    stop: str | list[str] | None = None
    user: str | None = Field(default=None, max_length=256)
    rag_options: OpenAIRagOptions | None = None
    agentic: bool | None = None
    agentic_max_steps: int | None = Field(default=None, ge=1, le=4)


class OpenAICitation(BaseModel):
    index: int
    source: str
    page: Any = None
    score: float = 0.0
    snippet: str = ""
    bboxes: list[dict[str, Any]] = Field(default_factory=list)
    section_heading: str | None = None


class OpenAIUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class OpenAIModelObject(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int
    owned_by: str


class OpenAIModelListResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[OpenAIModelObject]


def openai_error_response(
    status_code: int,
    message: str,
    *,
    error_type: str,
    param: str | None = None,
    code: str | None = None,
) -> JSONResponse:
    envelope = OpenAIErrorEnvelope(
        error=OpenAIErrorDetail(
            message=message,
            type=error_type,
            param=param,
            code=code,
        )
    )
    return JSONResponse(status_code=status_code, content=envelope.model_dump())


class OpenAICompatError(Exception):
    """Structured error rendered using the standard OpenAI error envelope."""

    def __init__(
        self,
        status_code: int,
        message: str,
        *,
        error_type: str = "invalid_request_error",
        param: str | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_type = error_type
        self.param = param
        self.code = code

    def to_response(self) -> JSONResponse:
        return openai_error_response(
            self.status_code,
            self.message,
            error_type=self.error_type,
            param=self.param,
            code=self.code,
        )
