"""Execution result Pydantic models."""

from typing import Literal

from pydantic import BaseModel, Field

from .intent import ScoredIntent


class MermaidResult(BaseModel):
    """Result from the Mermaid diagram renderer."""

    code: str
    diagram_type: Literal["flowchart", "sequence", "classDiagram"]
    is_valid: bool
    error: str | None = None


class ManimResult(BaseModel):
    """Result from the Manim animation renderer."""

    code: str
    is_valid_syntax: bool
    video_path: str | None = None  # Path to rendered MP4 file
    error: str | None = None


class ExecutionResult(BaseModel):
    """Result from the Executor node."""

    response: str
    intent: str
    confidence: float = Field(ge=0.0, le=1.0)
    diagram_code: str | None = None
    manim_code: str | None = None
    error: str | None = None


class ClarificationResult(BaseModel):
    """Result from the ClarificationAgent node."""

    question: str
    top_candidates: list[ScoredIntent]
    missing_fields: list[str] | None = None
    clarification_count: int = Field(ge=0, le=3)
