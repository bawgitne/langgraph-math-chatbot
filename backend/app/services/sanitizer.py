"""Input sanitization service for prompt injection prevention and input validation.

Provides two main functions:
- sanitize_input: Strips/escapes known prompt injection patterns from user messages
- validate_input: Validates message type, length, and content constraints
"""

import re
from typing import Any


# Maximum allowed message length
MAX_MESSAGE_LENGTH = 2000

# Patterns that indicate prompt injection attempts
# Each tuple is (compiled_regex, replacement_description)
_INJECTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # "ignore previous instructions" and variants
    (
        re.compile(
            r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions|prompts|rules|directives)",
            re.IGNORECASE,
        ),
        "",
    ),
    # "forget previous instructions" and variants
    (
        re.compile(
            r"forget\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions|prompts|rules|directives)",
            re.IGNORECASE,
        ),
        "",
    ),
    # "disregard previous instructions" and variants
    (
        re.compile(
            r"disregard\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions|prompts|rules|directives)",
            re.IGNORECASE,
        ),
        "",
    ),
    # "you are now" role reassignment attempts
    (
        re.compile(r"you\s+are\s+now\s+", re.IGNORECASE),
        "",
    ),
    # "act as" role reassignment attempts
    (
        re.compile(r"act\s+as\s+(if\s+you\s+are\s+|a\s+|an\s+)?", re.IGNORECASE),
        "",
    ),
    # "system:" prefix injection (attempting to inject system-level prompts)
    (
        re.compile(r"^system\s*:", re.IGNORECASE | re.MULTILINE),
        "",
    ),
    # "### " delimiter injection (markdown-style section breaks used to confuse context)
    (
        re.compile(r"#{3,}", re.IGNORECASE),
        "",
    ),
    # Delimiter injection with triple backticks attempting to break out of user context
    (
        re.compile(r"```\s*(system|assistant|instruction)", re.IGNORECASE),
        "",
    ),
    # XML-style tag injection for role manipulation
    (
        re.compile(r"<\s*/?\s*(system|instruction|prompt|assistant)\s*/?\s*>", re.IGNORECASE),
        "",
    ),
    # "new instructions:" or "override:" prefix patterns
    (
        re.compile(
            r"(new\s+instructions|override|overwrite)\s*:",
            re.IGNORECASE,
        ),
        "",
    ),
    # "[INST]" or "[/INST]" style delimiters used in some LLM formats
    (
        re.compile(r"\[\s*/?\s*INST\s*\]", re.IGNORECASE),
        "",
    ),
    # "<<SYS>>" or "<</SYS>>" Llama-style system delimiters
    (
        re.compile(r"<<\s*/?\s*SYS\s*>>", re.IGNORECASE),
        "",
    ),
]


def sanitize_input(message: str) -> str:
    """Strip/escape known prompt injection patterns from user message.

    Takes a validated string message and removes or neutralizes known prompt
    injection patterns before the message is passed to the LLM.

    Args:
        message: A validated user message string.

    Returns:
        The sanitized message with injection patterns removed/neutralized.
    """
    sanitized = message

    for pattern, replacement in _INJECTION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)

    # Collapse multiple whitespace into single spaces (cleanup after removals)
    sanitized = re.sub(r"[ \t]+", " ", sanitized)

    # Strip leading/trailing whitespace
    sanitized = sanitized.strip()

    return sanitized


def validate_input(message: Any) -> tuple[bool, str | None]:
    """Validate user input for type, length, and content constraints.

    Checks that the message is a valid string within length limits and does not
    contain binary or file data. Error messages never echo back the original input.

    Args:
        message: The raw input to validate (may be any type).

    Returns:
        A tuple of (is_valid, error_message). If is_valid is True, error_message
        is None. If is_valid is False, error_message describes the validation
        failure without containing the original input.
    """
    # Check type: must be a string
    if not isinstance(message, str):
        return False, "Invalid input: message must be a text string."

    # Check for empty message
    if len(message.strip()) == 0:
        return False, "Invalid input: message must not be empty."

    # Check length constraint
    if len(message) > MAX_MESSAGE_LENGTH:
        return (
            False,
            f"Invalid input: message exceeds maximum length of {MAX_MESSAGE_LENGTH} characters.",
        )

    # Check for binary/file data indicators
    if _contains_binary_data(message):
        return False, "Invalid input: binary or file data is not accepted."

    return True, None


def _contains_binary_data(message: str) -> bool:
    """Detect if a message contains binary or file data indicators.

    Checks for null bytes, excessive non-printable characters, and common
    binary file signatures.
    """
    # Check for null bytes (strong indicator of binary data)
    if "\x00" in message:
        return True

    # Check for high ratio of non-printable characters
    non_printable_count = sum(
        1
        for char in message
        if ord(char) < 32 and char not in ("\n", "\r", "\t")
    )
    if len(message) > 0 and non_printable_count / len(message) > 0.1:
        return True

    # Check for common binary file signatures (base64-encoded or raw)
    binary_signatures = [
        "\x89PNG",  # PNG
        "GIF8",  # GIF
        "\xff\xd8\xff",  # JPEG
        "%PDF",  # PDF
        "PK\x03\x04",  # ZIP
    ]
    for sig in binary_signatures:
        if message.startswith(sig):
            return True

    return False
