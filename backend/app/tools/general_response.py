"""General Response tool — generates text responses using the LLM provider rotator."""

from app.services.provider_rotator import LLMProviderRotator


async def general_response(message: str, rotator: LLMProviderRotator) -> str:
    """Generate a helpful text response for a general user query.

    Builds a system prompt for a helpful AI assistant and calls the LLM
    via the provider rotator. The rotator already handles 30-second timeout
    and automatic provider failover on rate-limit errors.

    Args:
        message: The user's message to respond to.
        rotator: LLMProviderRotator instance for making LLM calls.

    Returns:
        The generated text response as a string.

    Raises:
        AllProvidersUnavailableError: If all providers are rate-limited.
    """
    system_prompt = (
        "You are a helpful, knowledgeable AI assistant. "
        "Provide clear, accurate, and concise responses to user questions. "
        "If you're unsure about something, say so rather than guessing. "
        "Format your responses with appropriate structure when helpful "
        "(bullet points, numbered lists, etc.)."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message},
    ]

    response = await rotator.invoke(messages)
    return response
