"""Confidence-based routing function for the LangGraph conditional edge."""

from app.models.state import ChatState

CONFIDENCE_THRESHOLD = 0.7
MAX_CLARIFICATION_COUNT = 3


def route_decision(state: ChatState) -> str:
    """Determine the next node based on intent confidence and clarification count.

    This is the conditional edge function for the LangGraph graph.

    Routing logic:
        - "execute" if intent_confidence >= 0.7
        - "clarify" if intent_confidence < 0.7 AND clarification_count < 3
        - "execute" if clarification_count >= 3 (force-route regardless of confidence)

    Args:
        state: The current ChatState containing intent_confidence and clarification_count.

    Returns:
        "execute" or "clarify" — the name of the next node to invoke.
    """
    if state["clarification_count"] >= MAX_CLARIFICATION_COUNT:
        return "execute"

    if state["intent_confidence"] >= CONFIDENCE_THRESHOLD:
        return "execute"

    return "clarify"
