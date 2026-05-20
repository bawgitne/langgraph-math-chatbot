"""Tests for the LangGraph state graph assembly."""

import pytest
from unittest.mock import AsyncMock, patch

from app.graph import invoke_graph, graph


class TestGraphStructure:
    """Test that the graph is assembled correctly."""

    def test_graph_has_intent_classifier_node(self):
        """Graph should contain the intent_classifier node."""
        assert "intent_classifier" in graph.nodes

    def test_graph_has_clarification_agent_node(self):
        """Graph should contain the clarification_agent node."""
        assert "clarification_agent" in graph.nodes

    def test_graph_has_executor_node(self):
        """Graph should contain the executor node."""
        assert "executor" in graph.nodes

    def test_graph_entry_point_is_intent_classifier(self):
        """Graph entry point should be intent_classifier."""
        # After compilation, __start__ should connect to intent_classifier
        edges = graph.get_graph().edges
        start_edges = [e for e in edges if e.source == "__start__"]
        assert len(start_edges) == 1
        assert start_edges[0].target == "intent_classifier"

    def test_graph_has_conditional_edges_from_intent_classifier(self):
        """intent_classifier should have conditional edges to executor and clarification_agent."""
        edges = graph.get_graph().edges
        conditional_edges = [e for e in edges if e.source == "intent_classifier" and e.conditional]
        targets = {e.target for e in conditional_edges}
        assert "executor" in targets
        assert "clarification_agent" in targets

    def test_graph_has_loop_edge_from_clarification_to_classifier(self):
        """clarification_agent should loop back to intent_classifier."""
        edges = graph.get_graph().edges
        loop_edges = [e for e in edges if e.source == "clarification_agent" and e.target == "intent_classifier"]
        assert len(loop_edges) == 1

    def test_graph_executor_connects_to_end(self):
        """executor should connect to __end__."""
        edges = graph.get_graph().edges
        end_edges = [e for e in edges if e.source == "executor" and e.target == "__end__"]
        assert len(end_edges) == 1


class TestInvokeGraph:
    """Test the invoke_graph function."""

    @pytest.mark.asyncio
    async def test_invoke_graph_creates_initial_state(self):
        """invoke_graph should create a proper initial state and invoke the graph."""
        mock_result = {
            "message": "draw a flowchart",
            "combined_message": "",
            "current_intent": "draw_diagram",
            "intent_confidence": 0.95,
            "top_intents": [{"intent": "draw_diagram", "confidence": 0.95}],
            "clarification_count": 0,
            "clarification_history": [],
            "response": "Here's your diagram:",
            "diagram_code": "flowchart TD\n  A-->B",
            "manim_code": None,
            "error": None,
            "route_decision": "end",
            "provider_used": "groq",
            "duration_ms": 500,
        }

        with patch.object(graph, "ainvoke", new_callable=AsyncMock) as mock_ainvoke:
            mock_ainvoke.return_value = mock_result
            result = await invoke_graph("draw a flowchart")

            # Verify ainvoke was called with correct initial state
            call_args = mock_ainvoke.call_args[0][0]
            assert call_args["message"] == "draw a flowchart"
            assert call_args["combined_message"] == ""
            assert call_args["current_intent"] is None
            assert call_args["intent_confidence"] == 0.0
            assert call_args["top_intents"] == []
            assert call_args["clarification_count"] == 0
            assert call_args["clarification_history"] == []
            assert call_args["response"] is None
            assert call_args["diagram_code"] is None
            assert call_args["manim_code"] is None
            assert call_args["error"] is None
            assert call_args["route_decision"] == ""
            assert call_args["provider_used"] is None
            assert call_args["duration_ms"] == 0

            # Verify result is returned
            assert result == mock_result

    @pytest.mark.asyncio
    async def test_invoke_graph_returns_dict(self):
        """invoke_graph should return a dict (the final state)."""
        mock_result = {"message": "hello", "response": "Hi there!"}

        with patch.object(graph, "ainvoke", new_callable=AsyncMock) as mock_ainvoke:
            mock_ainvoke.return_value = mock_result
            result = await invoke_graph("hello")
            assert isinstance(result, dict)
