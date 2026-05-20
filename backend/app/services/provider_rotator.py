"""LLM Provider Rotator with round-robin selection and rate-limit handling."""

import json
import os
import time
from dataclasses import dataclass, field

import httpx
from pydantic import BaseModel

from app.models.providers import PROVIDER_CONFIGS


@dataclass
class ProviderStatus:
    """Runtime status for a single LLM provider."""

    name: str
    api_key_env: str
    base_url: str
    model: str
    is_available: bool = True
    rate_limited_until: float = 0.0  # Unix timestamp
    requests_this_minute: int = 0
    requests_today: int = 0
    minute_limit: int = 30
    daily_limit: int = 1500
    last_minute_reset: float = field(default_factory=time.time)
    last_day_reset: float = field(default_factory=time.time)
    supports_structured: bool = True


class AllProvidersUnavailableError(Exception):
    """Raised when all LLM providers are rate-limited or unavailable."""

    def __init__(self, estimated_retry_seconds: int = 60):
        self.estimated_retry_seconds = estimated_retry_seconds
        super().__init__(
            f"All AI providers are temporarily unavailable. "
            f"Please retry in {estimated_retry_seconds} seconds."
        )


class LLMProviderRotator:
    """Round-robin LLM provider rotation with rate-limit handling.

    Manages 6 free LLM providers, selecting the next available one
    for each request. Handles HTTP 429 responses by marking providers
    as rate-limited with a 60-second cooldown.
    """

    def __init__(self) -> None:
        self.providers: list[ProviderStatus] = []
        self.current_index: int = 0
        self.last_provider_used: str | None = None
        self.last_model_used: str | None = None

        for config in PROVIDER_CONFIGS:
            self.providers.append(
                ProviderStatus(
                    name=config.name,
                    api_key_env=config.api_key_env,
                    base_url=config.base_url,
                    model=config.model,
                    minute_limit=config.rpm_limit,
                    daily_limit=config.rpd_limit,
                    supports_structured=config.supports_structured,
                )
            )

    def _reset_counters_if_needed(self, provider: ProviderStatus) -> None:
        """Reset per-minute and per-day counters based on elapsed time."""
        now = time.time()

        # Reset minute counter if 60+ seconds have passed
        if now - provider.last_minute_reset >= 60.0:
            provider.requests_this_minute = 0
            provider.last_minute_reset = now

        # Reset daily counter if 24+ hours have passed
        if now - provider.last_day_reset >= 86400.0:
            provider.requests_today = 0
            provider.last_day_reset = now

    def _is_provider_available(self, provider: ProviderStatus) -> bool:
        """Check if a provider is currently available for requests."""
        now = time.time()

        # Check if provider is marked unavailable
        if not provider.is_available:
            return False

        # Check if still rate-limited
        if provider.rate_limited_until > now:
            return False

        # Reset counters if windows have elapsed
        self._reset_counters_if_needed(provider)

        # Check RPM limit
        if provider.requests_this_minute >= provider.minute_limit:
            return False

        # Check RPD limit
        if provider.requests_today >= provider.daily_limit:
            return False

        # Check if API key is configured
        api_key = os.environ.get(provider.api_key_env)
        if not api_key:
            return False

        return True

    def get_next_available_provider(self) -> ProviderStatus | None:
        """Find the next available provider using round-robin selection.

        Starts from current_index and cycles through all providers,
        skipping any that are rate-limited or over their request limits.

        Returns:
            The next available ProviderStatus, or None if all are unavailable.
        """
        num_providers = len(self.providers)

        for i in range(num_providers):
            index = (self.current_index + i) % num_providers
            provider = self.providers[index]

            if self._is_provider_available(provider):
                # Advance index to the next position for future calls
                self.current_index = (index + 1) % num_providers
                return provider

        return None

    def mark_rate_limited(self, provider: ProviderStatus) -> None:
        """Mark a provider as rate-limited with a 60-second cooldown.

        Args:
            provider: The provider to mark as rate-limited.
        """
        provider.rate_limited_until = time.time() + 60.0

    def _record_request(self, provider: ProviderStatus) -> None:
        """Record that a request was made to a provider."""
        self._reset_counters_if_needed(provider)
        provider.requests_this_minute += 1
        provider.requests_today += 1

    async def invoke(self, messages: list[dict], **kwargs) -> str:
        """Call the next available LLM provider using OpenAI-compatible chat completions.

        Tries providers in round-robin order. On HTTP 429, marks the provider
        as rate-limited and retries with the next available provider.

        Args:
            messages: List of message dicts with 'role' and 'content' keys.
            **kwargs: Additional parameters passed to the API (temperature, max_tokens, etc.)

        Returns:
            The assistant's response content as a string.

        Raises:
            AllProvidersUnavailableError: If no providers are available.
        """
        attempted = set()
        num_providers = len(self.providers)

        while len(attempted) < num_providers:
            provider = self.get_next_available_provider()

            if provider is None:
                break

            if provider.name in attempted:
                break

            attempted.add(provider.name)

            api_key = os.environ.get(provider.api_key_env, "")
            url = f"{provider.base_url}/chat/completions"

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }

            payload: dict = {
                "model": provider.model,
                "messages": messages,
                **kwargs,
            }

            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.post(url, json=payload, headers=headers)

                if response.status_code == 429:
                    self.mark_rate_limited(provider)
                    continue

                response.raise_for_status()
                self._record_request(provider)
                self.last_provider_used = provider.name
                self.last_model_used = provider.model

                data = response.json()
                return data["choices"][0]["message"]["content"]

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    self.mark_rate_limited(provider)
                    continue
                raise

            except (httpx.TimeoutException, httpx.ConnectError):
                # Mark as temporarily unavailable and try next
                self.mark_rate_limited(provider)
                continue

        # All providers exhausted
        estimated_retry = self._estimate_retry_seconds()
        raise AllProvidersUnavailableError(estimated_retry_seconds=estimated_retry)

    async def invoke_structured(
        self, messages: list[dict], schema: type[BaseModel]
    ) -> BaseModel:
        """Call LLM with structured output parsing.

        For providers that support structured output, uses the response_format parameter.
        For others, requests JSON output and parses it manually.

        Args:
            messages: List of message dicts with 'role' and 'content' keys.
            schema: Pydantic model class to parse the response into.

        Returns:
            An instance of the provided schema populated with the LLM response.

        Raises:
            AllProvidersUnavailableError: If no providers are available.
        """
        attempted = set()
        num_providers = len(self.providers)

        # Build schema description for the prompt
        schema_json = schema.model_json_schema()
        schema_instruction = (
            f"\nRespond with valid JSON matching this schema:\n"
            f"{json.dumps(schema_json, indent=2)}\n"
            f"Return ONLY the JSON object, no additional text."
        )

        while len(attempted) < num_providers:
            provider = self.get_next_available_provider()

            if provider is None:
                break

            if provider.name in attempted:
                break

            attempted.add(provider.name)

            api_key = os.environ.get(provider.api_key_env, "")
            url = f"{provider.base_url}/chat/completions"

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }

            # Build messages with schema instruction
            structured_messages = list(messages)
            if structured_messages and structured_messages[-1]["role"] == "user":
                structured_messages[-1] = {
                    "role": "user",
                    "content": structured_messages[-1]["content"] + schema_instruction,
                }
            else:
                structured_messages.append(
                    {"role": "user", "content": schema_instruction}
                )

            payload: dict = {
                "model": provider.model,
                "messages": structured_messages,
            }

            # Use response_format for providers that support structured output
            if provider.supports_structured:
                payload["response_format"] = {"type": "json_object"}

            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.post(url, json=payload, headers=headers)

                if response.status_code == 429:
                    self.mark_rate_limited(provider)
                    continue

                response.raise_for_status()
                self._record_request(provider)
                self.last_provider_used = provider.name
                self.last_model_used = provider.model

                data = response.json()
                content = data["choices"][0]["message"]["content"]

                # Parse the JSON response into the schema
                parsed = self._extract_json(content)
                return schema.model_validate(parsed)

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    self.mark_rate_limited(provider)
                    continue
                raise

            except (httpx.TimeoutException, httpx.ConnectError):
                self.mark_rate_limited(provider)
                continue

            except (json.JSONDecodeError, ValueError):
                # If JSON parsing fails, try next provider
                continue

        estimated_retry = self._estimate_retry_seconds()
        raise AllProvidersUnavailableError(estimated_retry_seconds=estimated_retry)

    def _extract_json(self, content: str) -> dict:
        """Extract JSON from LLM response content.

        Handles cases where the response may contain markdown code blocks
        or extra text around the JSON.
        """
        # Try direct parse first
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

        # Try extracting from markdown code block
        if "```json" in content:
            start = content.index("```json") + 7
            end = content.index("```", start)
            return json.loads(content[start:end].strip())

        if "```" in content:
            start = content.index("```") + 3
            end = content.index("```", start)
            return json.loads(content[start:end].strip())

        # Try finding JSON object boundaries
        start = content.find("{")
        end = content.rfind("}") + 1
        if start != -1 and end > start:
            return json.loads(content[start:end])

        raise ValueError(f"Could not extract JSON from response: {content[:200]}")

    def _estimate_retry_seconds(self) -> int:
        """Estimate how many seconds until the next provider becomes available."""
        now = time.time()
        earliest_available = float("inf")

        for provider in self.providers:
            if provider.rate_limited_until > now:
                wait_time = provider.rate_limited_until - now
                earliest_available = min(earliest_available, wait_time)
            elif provider.requests_this_minute >= provider.minute_limit:
                # Will reset when the minute window expires
                wait_time = 60.0 - (now - provider.last_minute_reset)
                earliest_available = min(earliest_available, max(0, wait_time))

        if earliest_available == float("inf"):
            return 60  # Default fallback

        return max(1, int(earliest_available))

    def get_health_status(self) -> dict:
        """Return provider availability status without exposing API keys.

        Returns:
            Dictionary with provider names as keys and status info as values.
        """
        now = time.time()
        status = {}

        for provider in self.providers:
            self._reset_counters_if_needed(provider)

            has_key = bool(os.environ.get(provider.api_key_env))
            is_rate_limited = provider.rate_limited_until > now
            cooldown_remaining = (
                max(0, int(provider.rate_limited_until - now))
                if is_rate_limited
                else 0
            )

            status[provider.name] = {
                "is_available": self._is_provider_available(provider),
                "has_api_key": has_key,
                "is_rate_limited": is_rate_limited,
                "cooldown_remaining_seconds": cooldown_remaining,
                "requests_this_minute": provider.requests_this_minute,
                "requests_today": provider.requests_today,
                "minute_limit": provider.minute_limit,
                "daily_limit": provider.daily_limit,
                "model": provider.model,
            }

        return status
