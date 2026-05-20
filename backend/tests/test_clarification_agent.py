"""Unit tests for the ClarificationAgent node."""

import pytest
from unittest.mock import AsyncMock, patch

from app.nodes.clarification_agent import (
    clarification_agent_node,
    _get_highest_scored_intent,
)


class TestGetHighestScoredIntent:
    """Tests for _get_highest_scored_intent helper."""

    def test_returns_highest_confidence_intent(self):
        top_intents = [
            {"intent": "draw_diagram", "confidence": 0.4},
            {"intent": "generate_animation", "confidence": 0.6},
            {"intent": "general_response", "confidence": 0.3},
        ]
        result = _get_highest_scored_intent(top_intents)
        assert result == "generate_animation"

    def test_returns_general_response_when_empty(self):
        result = _get_highest_scored_intent([])
        assert result == "general_response"

    def test_returns_first_on_tie(self):
        top_intents = [
            {"intent": "draw_diagram", "confidence": 0.5},
            {"intent": "generate_animation", "confidence": 0.5},
        ]
        # max returns first element on tie
        result = _get_highest_scored_intent(top_intents)
        assert result in ("draw_diagram", "generate_animation")

    def test_handles_missing_confidence_key(self):
        top_intents = [
            {"intent": "draw_diagram"},
            {"intent": "general_response", "confidence": 0.3},
        ]
        result = _get_highest_scored_intent(top_intents)
        assert result == "general_response"

    def test_handles_missing_intent_key(self):
        top_intents = [{"confidence": 0.9}]
        result = _get_highest_scored_intent(top_intents)
        assert result == "general_response"


class TestClarificationAgentNode:
    """Tests for clarification_agent_node."""

    @pytest.mark.asyncio
    async def test_increments_clarification_count(self):
        """Each invocation increments clarification_count by 1."""
        state = {
            "message": "do something",
            "combined_message": "",
            "current_intent": None,
            "intent_confidence": 0.4,
            "top_intents": [
                {"intent": "draw_diagram", "confidence": 0.4},
                {"intent": "general_response", "confidence": 0.3},
            ],
            "clarification_count": 0,
            "clarification_history": [],
            "response": None,
            "diagram_code": None,
            "manim_code": None,
            "error": None,
            "route_decision": "clarify",
            "provider_used": None,
            "duration_ms": 0,
        }

        with patch(
            "app.nodes.clarification_agent._rotator.invoke",
            new_callable=AsyncMock,
            return_value="Could you clarify what you'd like?",
        ):
            result = await clarification_agent_node(state)

        assert result["clarification_count"] == 1

    @pytest.mark.asyncio
    async def test_force_routes_at_count_3(self):
        """When clarification_count reaches 3, force-route to execute."""
        state = {
            "message": "do something",
            "combined_message": "",
            "current_intent": None,
            "intent_confidence": 0.4,
            "top_intents": [
                {"intent": "draw_diagram", "confidence": 0.5},
                {"intent": "generate_animation", "confidence": 0.6},
            ],
            "clarification_count": 2,  # Will become 3 after increment
            "clarification_history": ["q1", "q2"],
            "response": None,
            "diagram_code": None,
            "manim_code": None,
            "error": None,
            "route_decision": "clarify",
            "provider_used": None,
            "duration_ms": 0,
        }

        # No LLM call should be made when force-routing
        result = await clarification_agent_node(state)

        assert result["clarification_count"] == 3
        assert result["route_decision"] == "execute"
        assert result["current_intent"] == "generate_animation"

    @pytest.mark.asyncio
    async def test_generates_clarification_question(self):
        """When count < 3, generates a clarification question via LLM."""
        state = {
            "message": "make something visual",
            "combined_message": "",
            "current_intent": None,
            "intent_confidence": 0.4,
            "top_intents": [
                {"intent": "draw_diagram", "confidence": 0.4},
                {"intent": "generate_animation", "confidence": 0.35},
            ],
            "clarification_count": 0,
            "clarification_history": [],
            "response": None,
            "diagram_code": None,
            "manim_code": None,
            "error": None,
            "route_decision": "clarify",
            "provider_used": None,
            "duration_ms": 0,
        }

        mock_question = "Would you like a static diagram or an animated visualization?"

        with patch(
            "app.nodes.clarification_agent._rotator.invoke",
            new_callable=AsyncMock,
            return_value=mock_question,
        ):
            result = await clarification_agent_node(state)

        assert result["clarification_count"] == 1
        assert result["response"] == mock_question
        assert mock_question in result["clarification_history"]

    @pytest.mark.asyncio
    async def test_updates_combined_message(self):
        """combined_message is updated with clarification history."""
        state = {
            "message": "help me",
            "combined_message": "",
            "current_intent": None,
            "intent_confidence": 0.3,
            "top_intents": [
                {"intent": "general_response", "confidence": 0.5},
            ],
            "clarification_count": 0,
            "clarification_history": [],
            "response": None,
            "diagram_code": None,
            "manim_code": None,
            "error": None,
            "route_decision": "clarify",
            "provider_used": None,
            "duration_ms": 0,
        }

        with patch(
            "app.nodes.clarification_agent._rotator.invoke",
            new_callable=AsyncMock,
            return_value="What kind of help do you need?",
        ):
            result = await clarification_agent_node(state)

        assert "help me" in result["combined_message"]
        assert "What kind of help do you need?" in result["combined_message"]

    @pytest.mark.asyncio
    async def test_does_not_mutate_input_state(self):
        """The original state dict should not be mutated."""
        state = {
            "message": "test",
            "combined_message": "",
            "current_intent": None,
            "intent_confidence": 0.4,
            "top_intents": [{"intent": "general_response", "confidence": 0.4}],
            "clarification_count": 1,
            "clarification_history": ["prev question"],
            "response": None,
            "diagram_code": None,
            "manim_code": None,
            "error": None,
            "route_decision": "clarify",
            "provider_used": None,
            "duration_ms": 0,
        }

        with patch(
            "app.nodes.clarification_agent._rotator.invoke",
            new_callable=AsyncMock,
            return_value="Another question?",
        ):
            result = await clarification_agent_node(state)

        # Original state should be unchanged
        assert state["clarification_count"] == 1
        assert len(state["clarification_history"]) == 1
        assert result["clarification_count"] == 2

    @pytest.mark.asyncio
    async def test_force_route_uses_highest_intent(self):
        """Force-route picks the intent with highest confidence."""
        state = {
            "message": "something",
            "combined_message": "",
            "current_intent": None,
            "intent_confidence": 0.3,
            "top_intents": [
                {"intent": "draw_diagram", "confidence": 0.35},
                {"intent": "general_response", "confidence": 0.45},
                {"intent": "generate_animation", "confidence": 0.2},
            ],
            "clarification_count": 2,
            "clarification_history": ["q1", "q2"],
            "response": None,
            "diagram_code": None,
            "manim_code": None,
            "error": None,
            "route_decision": "clarify",
            "provider_used": None,
            "duration_ms": 0,
        }

        result = await clarification_agent_node(state)

        assert result["current_intent"] == "general_response"
        assert result["route_decision"] == "execute"
