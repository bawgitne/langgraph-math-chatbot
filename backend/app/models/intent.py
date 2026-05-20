"""Intent classification Pydantic models."""

from typing import Literal

from pydantic import BaseModel, Field

SUPPORTED_INTENTS = ["draw_diagram", "generate_animation", "general_response"]


class ScoredIntent(BaseModel):
    """A single scored intent entry."""

    intent: Literal["draw_diagram", "generate_animation", "general_response"]
    confidence: float = Field(ge=0.0, le=1.0)


class IntentClassification(BaseModel):
    """Structured output for intent classification."""

    intent: Literal["draw_diagram", "generate_animation", "general_response"]
    confidence: float = Field(ge=0.0, le=1.0)
    top_intents: list[ScoredIntent] = Field(min_length=1, max_length=3)
    reasoning: str
