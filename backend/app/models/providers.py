"""LLM provider configuration models."""

from dataclasses import dataclass


@dataclass
class ProviderConfig:
    """Configuration for a single LLM provider."""

    name: str  # "groq", "cerebras", etc.
    api_key_env: str  # Environment variable name for API key
    base_url: str  # API base URL
    model: str  # Model identifier
    rpm_limit: int  # Requests per minute limit
    rpd_limit: int  # Requests per day limit
    supports_structured: bool  # Whether provider supports structured output


PROVIDER_CONFIGS: list[ProviderConfig] = [
    ProviderConfig(
        name="groq",
        api_key_env="GROQ_API_KEY",
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.3-70b-versatile",
        rpm_limit=30,
        rpd_limit=14400,
        supports_structured=True,
    ),
    ProviderConfig(
        name="cerebras",
        api_key_env="CEREBRAS_API_KEY",
        base_url="https://api.cerebras.ai/v1",
        model="llama3.1-8b",
        rpm_limit=30,
        rpd_limit=1000,
        supports_structured=True,
    ),
    ProviderConfig(
        name="google_ai_studio",
        api_key_env="GOOGLE_AI_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        model="gemini-2.0-flash",
        rpm_limit=15,
        rpd_limit=1500,
        supports_structured=True,
    ),
    ProviderConfig(
        name="openrouter",
        api_key_env="OPENROUTER_API_KEY",
        base_url="https://openrouter.ai/api/v1",
        model="meta-llama/llama-3.3-70b-instruct:free",
        rpm_limit=20,
        rpd_limit=200,
        supports_structured=False,
    ),
    ProviderConfig(
        name="github_models",
        api_key_env="GITHUB_TOKEN",
        base_url="https://models.inference.ai.azure.com",
        model="gpt-4o-mini",
        rpm_limit=15,
        rpd_limit=150,
        supports_structured=True,
    ),
    ProviderConfig(
        name="mistral",
        api_key_env="MISTRAL_API_KEY",
        base_url="https://api.mistral.ai/v1",
        model="mistral-small-latest",
        rpm_limit=30,
        rpd_limit=2000,
        supports_structured=True,
    ),
]
