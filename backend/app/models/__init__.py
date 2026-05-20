"""Data models package.

Exports all core Pydantic models, TypedDict state, and provider configurations.
"""

from .api import ChatRequest, ChatResponse, ErrorResponse
from .intent import IntentClassification, ScoredIntent, SUPPORTED_INTENTS
from .providers import ProviderConfig, PROVIDER_CONFIGS
from .results import ClarificationResult, ExecutionResult, ManimResult, MermaidResult
from .state import ChatState

__all__ = [
    # API models
    "ChatRequest",
    "ChatResponse",
    "ErrorResponse",
    # Intent models
    "IntentClassification",
    "ScoredIntent",
    "SUPPORTED_INTENTS",
    # Provider models
    "ProviderConfig",
    "PROVIDER_CONFIGS",
    # Result models
    "ClarificationResult",
    "ExecutionResult",
    "ManimResult",
    "MermaidResult",
    # State
    "ChatState",
]
