"""Executor node — dispatches validated intents to the appropriate tool."""

import asyncio
import logging

from app.models.state import ChatState
from app.services.provider_rotator import (
    AllProvidersUnavailableError,
    LLMProviderRotator,
)

logger = logging.getLogger(__name__)

# Module-level ProviderRotator instance shared across invocations
_rotator = LLMProviderRotator()

# Timeout for LLM/tool calls in seconds
TOOL_TIMEOUT_SECONDS = 30


async def executor_node(state: ChatState) -> ChatState:
    """Execute the classified intent using the appropriate tool.

    Routes to the correct tool based on current_intent:
        - draw_diagram → mermaid_renderer
        - generate_animation → manim_renderer
        - general_response → general_response tool

    Sets state["response"], state["diagram_code"], state["manim_code"],
    or state["error"] based on the tool result.

    Args:
        state: The current ChatState with current_intent populated.

    Returns:
        Updated ChatState with execution results and route_decision = "end".
    """
    intent = state.get("current_intent")
    message = state.get("combined_message") or state.get("message", "")

    # Initialize output fields
    response: str | None = None
    diagram_code: str | None = None
    manim_code: str | None = None
    error: str | None = None

    try:
        if intent == "draw_diagram":
            response, diagram_code, error = await _execute_with_timeout(
                _run_mermaid_renderer(message)
            )
        elif intent == "generate_animation":
            response, manim_code, error = await _execute_with_timeout(
                _run_manim_renderer(message)
            )
        elif intent == "general_response":
            response, _, error = await _execute_with_timeout(
                _run_general_response(message)
            )
        else:
            error = f"Unknown intent: {intent}"
            response = "I'm not sure how to handle that request."

    except asyncio.TimeoutError:
        error = f"Tool execution timed out after {TOOL_TIMEOUT_SECONDS} seconds."
        response = "Sorry, the request took too long to process. Please try again."
        logger.warning("Executor timed out for intent=%s", intent)

    except AllProvidersUnavailableError as e:
        error = str(e)
        response = (
            "All AI providers are temporarily unavailable. "
            f"Please retry in {e.estimated_retry_seconds} seconds."
        )
        logger.warning("All providers unavailable during execution: %s", e)

    except Exception as e:
        error = f"Execution failed: {type(e).__name__}: {e}"
        response = "An error occurred while processing your request. Please try again."
        logger.exception("Unexpected error in executor_node for intent=%s", intent)

    return {
        **state,
        "response": response,
        "diagram_code": diagram_code,
        "manim_code": manim_code,
        "error": error,
        "route_decision": "end",
    }


async def _execute_with_timeout(coro) -> tuple[str | None, str | None, str | None]:
    """Wrap a coroutine with the configured timeout.

    Returns:
        The result from the coroutine (propagates the tuple).

    Raises:
        asyncio.TimeoutError: If the coroutine exceeds TOOL_TIMEOUT_SECONDS.
    """
    return await asyncio.wait_for(coro, timeout=TOOL_TIMEOUT_SECONDS)


async def _run_mermaid_renderer(message: str) -> tuple[str | None, str | None, str | None]:
    """Call the Mermaid renderer tool and return (response, diagram_code, error).

    Uses lazy import so the module works even before tools are implemented.
    """
    try:
        from app.tools.mermaid_renderer import mermaid_renderer
    except ImportError:
        return (
            None,
            None,
            "Mermaid renderer tool is not available.",
        )

    try:
        result = await mermaid_renderer(
            message=message, diagram_type=None, rotator=_rotator
        )

        if result.is_valid:
            return (
                f"Here's your {result.diagram_type} diagram:",
                result.code,
                None,
            )
        else:
            return (
                "I generated a diagram but it may contain syntax issues.",
                result.code,
                result.error,
            )

    except Exception as e:
        return (
            None,
            None,
            f"Mermaid rendering failed: {type(e).__name__}: {e}",
        )


async def _run_manim_renderer(message: str) -> tuple[str | None, str | None, str | None]:
    """Call the Manim renderer tool and return (response, manim_code, error).

    Uses lazy import so the module works even before tools are implemented.
    """
    try:
        from app.tools.manim_renderer import manim_renderer
    except ImportError:
        return (
            None,
            None,
            "Manim renderer tool is not available.",
        )

    try:
        result = await manim_renderer(message=message, rotator=_rotator)

        if not result.is_valid_syntax:
            return (
                "I generated animation code but it has syntax issues.",
                result.code,
                result.error,
            )

        # Return code immediately — video rendering happens separately via /api/render-manim
        return (
            "Here's your Manim animation code. Rendering video...",
            result.code,
            None,
        )

    except Exception as e:
        return (
            None,
            None,
            f"Manim rendering failed: {type(e).__name__}: {e}",
        )


async def _run_general_response(message: str) -> tuple[str | None, str | None, str | None]:
    """Call the general response tool and return (response, None, error).

    Uses lazy import so the module works even before tools are implemented.
    """
    try:
        from app.tools.general_response import general_response
    except ImportError:
        return (
            None,
            None,
            "General response tool is not available.",
        )

    try:
        result = await general_response(message=message, rotator=_rotator)
        return (result, None, None)

    except Exception as e:
        return (
            None,
            None,
            f"General response failed: {type(e).__name__}: {e}",
        )
