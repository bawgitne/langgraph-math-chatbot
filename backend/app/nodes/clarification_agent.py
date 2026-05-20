"""ClarificationAgent LangGraph node.

Generates targeted clarification questions when intent confidence is below 0.7.
Tracks clarification attempts and forces execution after 3 attempts.
"""

from app.models.state import ChatState
from app.services.provider_rotator import LLMProviderRotator

# Module-level ProviderRotator instance
_rotator = LLMProviderRotator()


async def clarification_agent_node(state: ChatState) -> ChatState:
    """Generate clarification question or force-route after max attempts.

    Preconditions:
        - state["intent_confidence"] < 0.7
        - state["top_intents"] is populated

    Postconditions:
        - state["clarification_count"] incremented by 1
        - state["response"] contains clarification question
        - OR state routes to Executor if max attempts reached

    Algorithm:
        1. Increment clarification_count
        2. If clarification_count >= 3: force-route to Executor with highest-scored intent
        3. Otherwise: generate clarification question presenting top intent candidates
        4. Return updated state
    """
    # Copy state to avoid mutating the input
    new_state = dict(state)

    # Step 1: Increment clarification_count
    clarification_count = new_state.get("clarification_count", 0) + 1
    new_state["clarification_count"] = clarification_count

    top_intents = new_state.get("top_intents", [])

    # Step 2: If count >= 3, force-route to executor with highest-scored intent
    if clarification_count >= 3:
        highest_intent = _get_highest_scored_intent(top_intents)
        new_state["route_decision"] = "execute"
        new_state["current_intent"] = highest_intent
        return new_state

    # Step 3: Generate clarification question via LLM
    clarification_question = await _generate_clarification_question(
        message=new_state.get("combined_message", "") or new_state.get("message", ""),
        top_intents=top_intents,
        clarification_history=new_state.get("clarification_history", []),
    )

    # Step 4: Set response to the clarification question
    new_state["response"] = clarification_question

    # Step 5: Append question to clarification_history
    history = list(new_state.get("clarification_history", []))
    history.append(clarification_question)
    new_state["clarification_history"] = history

    # Update combined_message with clarification history
    original_message = new_state.get("message", "")
    history_text = "\n".join(history)
    new_state["combined_message"] = f"{original_message}\n\n[Clarification history]\n{history_text}"

    return new_state


def _get_highest_scored_intent(top_intents: list[dict]) -> str:
    """Return the intent with the highest confidence from top_intents.

    Falls back to 'general_response' if top_intents is empty.
    """
    if not top_intents:
        return "general_response"

    best = max(top_intents, key=lambda x: x.get("confidence", 0.0))
    return best.get("intent", "general_response")


async def _generate_clarification_question(
    message: str,
    top_intents: list[dict],
    clarification_history: list[str],
) -> str:
    """Generate a clarification question using the LLM.

    Presents the top intent candidates and asks the user to clarify.
    """
    # Format intent candidates for the prompt
    candidates_text = "\n".join(
        f"- {item.get('intent', 'unknown')} (confidence: {item.get('confidence', 0.0):.2f})"
        for item in top_intents
    )

    # Build history context if available
    history_context = ""
    if clarification_history:
        history_context = (
            "\n\nPrevious clarification questions asked:\n"
            + "\n".join(f"- {q}" for q in clarification_history)
            + "\n\nDo NOT repeat these questions. Ask something different to narrow down the intent."
        )

    system_prompt = (
        "You are a helpful assistant that asks clarification questions. "
        "The user's message was ambiguous and could match multiple intents. "
        "Generate a single, concise clarification question that helps determine "
        "which intent the user actually wants. Present the top candidates naturally "
        "without using technical jargon."
    )

    user_prompt = (
        f"User message: \"{message}\"\n\n"
        f"Possible intents:\n{candidates_text}\n"
        f"{history_context}\n\n"
        "Generate a brief, friendly clarification question to help determine "
        "what the user is looking for. Do not list the intents by their technical names. "
        "Instead, describe what each option would do in plain language."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    response = await _rotator.invoke(messages, temperature=0.7, max_tokens=200)
    return response.strip()
