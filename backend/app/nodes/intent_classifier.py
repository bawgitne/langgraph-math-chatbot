"""IntentClassifier node for the LangGraph pipeline.

Classifies user input into one of three supported intents with a confidence score.
Routes to ClarificationAgent when confidence is below 0.7 threshold.
"""

from app.models.intent import IntentClassification, SUPPORTED_INTENTS
from app.models.state import ChatState
from app.services.provider_rotator import LLMProviderRotator

# Module-level singleton rotator instance
rotator = LLMProviderRotator()

CLASSIFICATION_SYSTEM_PROMPT = """You are an intent classification system. Analyze the user's message and determine what they actually need based on REASONING, not keyword matching.

## Available Intents:

1. **draw_diagram** — The user wants a STATIC visual representation showing relationships, structure, or flow between concepts. Think: boxes connected by arrows, organizational charts, process flows, system architecture. The output is a Mermaid.js diagram (flowchart, sequence diagram, class diagram).

2. **generate_animation** — The user wants a DYNAMIC mathematical or scientific visualization. Think: formulas being derived step-by-step, geometric shapes being constructed/transformed, physics simulations, mathematical proofs animated. The output is Python Manim code that produces a video.

3. **general_response** — The user wants a text-based answer: explanations, information, conversation, advice, code help, etc.

## How to Decide:

Ask yourself these questions:
- Does the request involve MATHEMATICAL CONTENT (formulas, equations, geometric constructions, proofs, calculations)? → Likely **generate_animation**
- Does the request involve showing RELATIONSHIPS between concepts, processes, or systems? → Likely **draw_diagram**
- Does the request just need a text explanation? → **general_response**

Key distinction: "biểu diễn/demonstrate/visualize a formula or shape" = animation (dynamic). "Vẽ sơ đồ/draw a diagram of relationships" = diagram (static).

## Output Format:

Provide:
- The primary intent
- A confidence score (0.0 to 1.0)
- Top 1-3 intents ranked by likelihood
- Your reasoning (1-2 sentences explaining WHY)

Confidence guidelines:
- 0.9-1.0: Clearly one intent, no ambiguity
- 0.7-0.89: Most likely this intent but could be another
- 0.5-0.69: Genuinely ambiguous
- Below 0.5: Very unclear"""


def _build_classification_messages(user_message: str) -> list[dict]:
    """Build the message list for the classification LLM call.

    Args:
        user_message: The user's message to classify.

    Returns:
        List of message dicts for the LLM API.
    """
    return [
        {"role": "system", "content": CLASSIFICATION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Classify the following user message:\n\n\"{user_message}\"",
        },
    ]


async def intent_classifier_node(state: ChatState) -> ChatState:
    """Classify user message into intent with confidence scoring.

    Uses combined_message if available (for re-classification after clarification),
    otherwise uses the original message.

    Preconditions:
        - state["message"] is a non-empty string
        - LLM provider is available via ProviderRotator

    Postconditions:
        - state["current_intent"] is one of SUPPORTED_INTENTS
        - state["intent_confidence"] is in [0.0, 1.0]
        - state["top_intents"] contains top-3 scored intents
        - state["route_decision"] is "execute" or "clarify"

    Args:
        state: The current ChatState.

    Returns:
        Updated ChatState with classification results and route_decision.
    """
    # Use combined_message if non-empty, otherwise use original message
    user_message = state.get("combined_message", "") or state["message"]

    # Build classification prompt
    messages = _build_classification_messages(user_message)

    # Call LLM via ProviderRotator with structured output
    classification: IntentClassification = await rotator.invoke_structured(
        messages, IntentClassification
    )

    # Convert top_intents to list of dicts for state
    top_intents_dicts = [
        {"intent": scored.intent, "confidence": scored.confidence}
        for scored in classification.top_intents
    ]

    # Determine route_decision based on confidence threshold
    confidence = classification.confidence
    clarification_count = state.get("clarification_count", 0)

    if confidence >= 0.7 or clarification_count >= 3:
        route_decision = "execute"
    else:
        route_decision = "clarify"

    # Return updated state
    return {
        **state,
        "current_intent": classification.intent,
        "intent_confidence": confidence,
        "top_intents": top_intents_dicts,
        "route_decision": route_decision,
    }
