"""Unit tests for the confidence-based routing function."""

import pytest

from app.nodes.routing import route_decision, CONFIDENCE_THRESHOLD, MAX_CLARIFICATION_COUNT


def _make_state(intent_confidence: float, clarification_count: int) -> dict:
    """Create a minimal ChatState dict for routing tests."""
    return {
        "message": "test",
        "combined_message": "test",
        "current_intent": "general_response",
        "intent_confidence": intent_confidence,
        "top_intents": [{"intent": "general_response", "confidence": intent_confidence}],
        "clarification_count": clarification_count,
        "clarification_history": [],
        "response": None,
        "diagram_code": None,
        "manim_code": None,
        "error": None,
        "route_decision": "",
        "provider_used": None,
        "duration_ms": 0,
    }


class TestRouteDecision:
    """Tests for route_decision function."""

    def test_high_confidence_routes_to_execute(self):
        state = _make_state(intent_confidence=0.9, clarification_count=0)
        assert route_decision(state) == "execute"

    def test_exact_threshold_routes_to_execute(self):
        state = _make_state(intent_confidence=0.7, clarification_count=0)
        assert route_decision(state) == "execute"

    def test_low_confidence_routes_to_clarify(self):
        state = _make_state(intent_confidence=0.5, clarification_count=0)
        assert route_decision(state) == "clarify"

    def test_low_confidence_with_clarifications_remaining_routes_to_clarify(self):
        state = _make_state(intent_confidence=0.3, clarification_count=2)
        assert route_decision(state) == "clarify"

    def test_max_clarifications_force_routes_to_execute(self):
        state = _make_state(intent_confidence=0.2, clarification_count=3)
        assert route_decision(state) == "execute"

    def test_over_max_clarifications_force_routes_to_execute(self):
        state = _make_state(intent_confidence=0.1, clarification_count=5)
        assert route_decision(state) == "execute"

    def test_zero_confidence_with_max_clarifications_routes_to_execute(self):
        state = _make_state(intent_confidence=0.0, clarification_count=3)
        assert route_decision(state) == "execute"

    def test_just_below_threshold_routes_to_clarify(self):
        state = _make_state(intent_confidence=0.69, clarification_count=0)
        assert route_decision(state) == "clarify"

    def test_confidence_one_routes_to_execute(self):
        state = _make_state(intent_confidence=1.0, clarification_count=0)
        assert route_decision(state) == "execute"

    def test_constants_are_correct(self):
        assert CONFIDENCE_THRESHOLD == 0.7
        assert MAX_CLARIFICATION_COUNT == 3
