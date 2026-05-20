"""Streaming version of the LangGraph pipeline with SSE event emissions.

Manually orchestrates nodes and emits events to an EventBus so the frontend
can visualize pipeline execution in realtime.
"""

import asyncio
import logging

from app.models.state import ChatState
from app.nodes.clarification_agent import clarification_agent_node
from app.nodes.executor import executor_node
from app.nodes.intent_classifier import intent_classifier_node, rotator as classifier_rotator
from app.nodes.routing import route_decision
from app.services.event_bus import EventBus, NodeStatus

logger = logging.getLogger(__name__)


def _get_model_label(rotator) -> str | None:
    """Get a human-readable model label from a rotator's last used provider."""
    if rotator.last_provider_used and rotator.last_model_used:
        return f"{rotator.last_provider_used}/{rotator.last_model_used}"
    return None


async def invoke_graph_streaming(message: str, event_bus: EventBus) -> dict:
    """Invoke the pipeline with event emissions for SSE streaming.

    Mirrors the logic of invoke_graph but emits events before/after each node
    so the frontend can show realtime pipeline visualization.

    Args:
        message: The user's input message.
        event_bus: EventBus instance to emit pipeline events to.

    Returns:
        The final state dict after pipeline execution.
    """
    state: ChatState = {
        "message": message,
        "combined_message": "",
        "current_intent": None,
        "intent_confidence": 0.0,
        "top_intents": [],
        "clarification_count": 0,
        "clarification_history": [],
        "response": None,
        "diagram_code": None,
        "manim_code": None,
        "error": None,
        "route_decision": "",
        "provider_used": None,
        "duration_ms": 0,
    }

    try:
        # --- Intent Classification ---
        event_bus.emit("intent_classifier", NodeStatus.RUNNING)

        state = await intent_classifier_node(state)

        model_label = _get_model_label(classifier_rotator)
        intent = state.get("current_intent", "unknown")
        confidence = state.get("intent_confidence", 0.0)
        event_bus.emit(
            "intent_classifier",
            NodeStatus.SUCCESS,
            model=model_label,
            detail=f"intent={intent}, confidence={confidence:.2f}",
        )

        # --- Routing Decision ---
        decision = route_decision(state)

        # --- Clarification Loop (if needed) ---
        if decision == "clarify":
            event_bus.emit("clarification_agent", NodeStatus.RUNNING)

            state = await clarification_agent_node(state)

            from app.nodes.clarification_agent import _rotator as clarification_rotator
            model_label = _get_model_label(clarification_rotator)
            event_bus.emit(
                "clarification_agent",
                NodeStatus.SUCCESS,
                model=model_label,
                detail=f"clarification_count={state.get('clarification_count', 0)}",
            )

            # After clarification, if route_decision was forced to "execute", proceed
            # Otherwise the pipeline would loop (but in SSE mode we just do one pass)
            if state.get("route_decision") == "execute":
                # Re-classify after forced route
                event_bus.emit("intent_classifier", NodeStatus.RUNNING)
                state = await intent_classifier_node(state)
                model_label = _get_model_label(classifier_rotator)
                intent = state.get("current_intent", "unknown")
                confidence = state.get("intent_confidence", 0.0)
                event_bus.emit(
                    "intent_classifier",
                    NodeStatus.SUCCESS,
                    model=model_label,
                    detail=f"intent={intent}, confidence={confidence:.2f} (re-classified)",
                )
                decision = "execute"
            else:
                # Clarification response is the final output (no execution needed)
                decision = "end"

        # --- Execution ---
        if decision == "execute":
            intent = state.get("current_intent", "general_response")

            # Emit executor running
            event_bus.emit("executor", NodeStatus.RUNNING)

            # Emit the specific tool node
            tool_node = _intent_to_tool_node(intent)
            event_bus.emit(tool_node, NodeStatus.RUNNING)

            state = await executor_node(state)

            # Get model info from executor's rotator
            from app.nodes.executor import _rotator as executor_rotator
            model_label = _get_model_label(executor_rotator)

            # Check for errors
            if state.get("error"):
                event_bus.emit(tool_node, NodeStatus.ERROR, model=model_label, detail=state["error"])
                event_bus.emit("executor", NodeStatus.ERROR, detail=state["error"])
            else:
                event_bus.emit(tool_node, NodeStatus.SUCCESS, model=model_label)
                event_bus.emit("executor", NodeStatus.SUCCESS, model=model_label)

    except Exception as e:
        logger.exception("Error in streaming pipeline: %s", e)
        # Emit error on whatever was running
        event_bus.emit("executor", NodeStatus.ERROR, detail=str(e))
        if not state.get("response"):
            state["response"] = "An error occurred while processing your request."
            state["error"] = str(e)

    return state


def _intent_to_tool_node(intent: str) -> str:
    """Map an intent to the corresponding tool node name for visualization."""
    mapping = {
        "draw_diagram": "mermaid_renderer",
        "generate_animation": "manim_renderer",
        "general_response": "general_response",
    }
    return mapping.get(intent, "general_response")
