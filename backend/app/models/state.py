"""LangGraph ChatState TypedDict definition."""

from typing import TypedDict


class ChatState(TypedDict):
    """State object for the LangGraph pipeline.

    All fields are managed within a single request lifecycle.
    No state is persisted between requests.
    """

    # Input
    message: str  # Current user message
    combined_message: str  # Original + clarification responses combined

    # Intent classification
    current_intent: str | None  # "draw_diagram" | "generate_animation" | "general_response"
    intent_confidence: float  # 0.0 - 1.0
    top_intents: list[dict]  # [{intent: str, confidence: float}] top-3

    # Clarification tracking (in-memory only, single request lifecycle)
    clarification_count: int  # 0-3, incremented per clarification attempt
    clarification_history: list[str]  # Previous clarification Q&A within this request

    # Execution result
    response: str | None  # Final text response
    diagram_code: str | None  # Mermaid.js code (if draw_diagram)
    manim_code: str | None  # Python Manim code (if generate_animation)
    error: str | None  # Error message if execution failed

    # Routing control
    route_decision: str  # "classify" | "clarify" | "execute" | "end"

    # Metadata (logged to stdout, not persisted)
    provider_used: str | None  # Which LLM provider handled this request
    duration_ms: int  # Total processing time
