"""API request and response Pydantic models."""

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Incoming chat request."""

    message: str = Field(
        min_length=1,
        max_length=2000,
        description="User text message",
    )


class ChatResponse(BaseModel):
    """Outgoing chat response (legacy)."""

    response: str = Field(description="Bot response text")
    intent: str = Field(description="Classified intent")
    confidence: float = Field(
        ge=0.0, le=1.0, description="Intent confidence score"
    )
    diagram_code: str | None = Field(
        default=None, description="Mermaid.js code if diagram was generated"
    )
    manim_code: str | None = Field(
        default=None, description="Python Manim code if animation was generated"
    )
    video_url: str | None = Field(
        default=None, description="URL to rendered Manim video if available"
    )


class LessonBlock(BaseModel):
    """A single block in a structured lesson response."""

    type: str = Field(description="Block type: TEXT, MANIM, or DIAGRAM")
    content: str = Field(description="Block content")


class LessonResponse(BaseModel):
    """Structured lesson response with typed blocks."""

    title: str = Field(description="Short title for the lesson")
    blocks: list[LessonBlock] = Field(description="Ordered list of lesson blocks")


class ErrorResponse(BaseModel):
    """Error response."""

    error: str = Field(description="Error message")
    detail: str | None = Field(default=None, description="Additional detail")
