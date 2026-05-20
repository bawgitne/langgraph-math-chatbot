"""Mermaid.js diagram renderer tool.

Generates syntactically valid Mermaid.js diagram code from user requests
using LLM providers via the ProviderRotator.
"""

import re
from typing import Literal

from app.models.results import MermaidResult
from app.services.provider_rotator import LLMProviderRotator

# Supported diagram types and their starting keywords
DIAGRAM_TYPE_KEYWORDS: dict[str, list[str]] = {
    "flowchart": ["flowchart", "graph"],
    "sequence": ["sequenceDiagram"],
    "classDiagram": ["classDiagram"],
}

# Keywords used for auto-detection from user message
DETECTION_KEYWORDS: dict[str, list[str]] = {
    "sequence": ["sequence", "interaction", "message flow", "communication"],
    "classDiagram": ["class", "inheritance", "interface", "object", "oop"],
    "flowchart": ["flow", "process", "steps", "decision", "workflow", "diagram"],
}

# Mermaid syntax rules per diagram type for the LLM prompt
SYNTAX_RULES: dict[str, str] = {
    "flowchart": """Mermaid.js Flowchart Syntax Rules:
- Start with 'flowchart TD' (top-down) or 'flowchart LR' (left-right)
- Nodes: A[Rectangle], B(Rounded), C{Diamond}, D([Stadium]), E[[Subroutine]]
- Edges: A --> B, A --- B, A -.-> B, A ==> B
- Labels on edges: A -->|text| B (NOTE: do NOT use |> — the correct syntax is -->|text| with NO > after the closing pipe)
- Subgraphs: subgraph title ... end
- Do NOT use special characters in node IDs (use only letters, numbers, underscores)
- Every node referenced in an edge must be defined
- Use proper indentation for readability""",
    "sequence": """Mermaid.js Sequence Diagram Syntax Rules:
- Start with 'sequenceDiagram'
- Participants: participant A, actor B
- Messages: A->>B: Message, A-->>B: Reply, A-xB: Lost
- Activations: activate A / deactivate A, or A->>+B / B-->>-A
- Notes: Note over A,B: text, Note right of A: text
- Loops: loop Description ... end
- Alt: alt Description ... else Description ... end
- Do NOT use special characters in participant names
- Each message must have a colon followed by the message text""",
    "classDiagram": """Mermaid.js Class Diagram Syntax Rules:
- Start with 'classDiagram'
- Classes: class ClassName { +method() returnType, -field type }
- Visibility: + public, - private, # protected, ~ package
- Relationships: A --|> B (inheritance), A --* B (composition), A --o B (aggregation), A --> B (association), A ..> B (dependency)
- Cardinality: A "1" --> "*" B
- Annotations: <<interface>>, <<abstract>>, <<enumeration>>
- Do NOT use special characters in class names
- Methods and fields go inside curly braces""",
}


def _detect_diagram_type(message: str) -> Literal["flowchart", "sequence", "classDiagram"]:
    """Auto-detect diagram type from user message content.

    Scans the message for keywords associated with each diagram type.
    Defaults to 'flowchart' if no strong signal is found.

    Args:
        message: The user's diagram request message.

    Returns:
        The detected diagram type.
    """
    message_lower = message.lower()

    # Score each type based on keyword matches
    scores: dict[str, int] = {"flowchart": 0, "sequence": 0, "classDiagram": 0}

    for diagram_type, keywords in DETECTION_KEYWORDS.items():
        for keyword in keywords:
            if keyword in message_lower:
                scores[diagram_type] += 1

    # Return the highest-scoring type, defaulting to flowchart on ties
    best_type = max(scores, key=lambda k: scores[k])

    # If no keywords matched at all, default to flowchart
    if scores[best_type] == 0:
        return "flowchart"

    return best_type  # type: ignore[return-value]


def _build_system_prompt(diagram_type: Literal["flowchart", "sequence", "classDiagram"]) -> str:
    """Build the system prompt with Mermaid.js syntax rules for the target type.

    Args:
        diagram_type: The type of diagram to generate.

    Returns:
        A system prompt string with syntax rules and instructions.
    """
    rules = SYNTAX_RULES[diagram_type]

    return f"""You are a Mermaid.js diagram code generator. Your task is to generate ONLY valid Mermaid.js code that visualizes the CONTENT and KNOWLEDGE of the topic the user describes.

{rules}

CRITICAL RULES:
1. Output ONLY the Mermaid.js code, no explanations or markdown formatting.
2. Do NOT wrap the code in ```mermaid``` code blocks.
3. The code MUST start with the correct diagram type keyword.
4. Ensure all brackets, parentheses, and braces are properly matched.
5. Use simple, descriptive node IDs without spaces or special characters (use underscores).
6. Keep the diagram clear and well-structured.
7. The diagram MUST be ABOUT the topic's actual content/knowledge/concepts — NOT about the process of creating a diagram.
8. For example, if the user asks about "information security", draw the key concepts of information security (CIA triad, encryption, authentication, threats, etc.) — do NOT draw a flowchart about how to make a diagram.
9. Focus on the SUBJECT MATTER, not the meta-process."""


def _extract_mermaid_code(response: str) -> str:
    """Extract Mermaid code from LLM response, stripping markdown code blocks if present.

    Args:
        response: Raw LLM response text.

    Returns:
        Cleaned Mermaid.js code string.
    """
    text = response.strip()

    # Strip markdown code blocks (```mermaid ... ``` or ``` ... ```)
    mermaid_block = re.search(r"```(?:mermaid)?\s*\n(.*?)```", text, re.DOTALL)
    if mermaid_block:
        text = mermaid_block.group(1).strip()

    # Fix common LLM syntax errors:
    # 1. -->|text|> should be -->|text| (extra > after pipe)
    text = re.sub(r"\|>\s", "| ", text)
    text = re.sub(r"\|>$", "|", text, flags=re.MULTILINE)
    # 2. -.->|text|> should be -.->|text|
    text = re.sub(r"\|>\s*(\w)", r"| \1", text)

    return text


def _validate_diagram_type_keyword(
    code: str, diagram_type: Literal["flowchart", "sequence", "classDiagram"]
) -> tuple[bool, str | None]:
    """Validate that the generated code starts with the correct diagram type keyword.

    Args:
        code: The generated Mermaid.js code.
        diagram_type: The expected diagram type.

    Returns:
        Tuple of (is_valid, error_message).
    """
    expected_keywords = DIAGRAM_TYPE_KEYWORDS[diagram_type]
    first_line = code.strip().split("\n")[0].strip()

    for keyword in expected_keywords:
        if first_line.lower().startswith(keyword.lower()):
            return True, None

    return False, (
        f"Expected diagram to start with one of {expected_keywords}, "
        f"but got: '{first_line[:50]}'"
    )


def _validate_structure(code: str) -> tuple[bool, str | None]:
    """Perform basic structural validation on Mermaid.js code.

    Checks:
    - Matching brackets [], parentheses (), and braces {}
    - Non-empty content after the diagram type declaration
    - Valid basic node syntax (at least one connection or declaration)

    Args:
        code: The generated Mermaid.js code.

    Returns:
        Tuple of (is_valid, error_message).
    """
    # Check matching brackets
    bracket_pairs = {"[": "]", "(": ")", "{": "}"}
    stack: list[str] = []

    for char in code:
        if char in bracket_pairs:
            stack.append(char)
        elif char in bracket_pairs.values():
            if not stack:
                return False, f"Unmatched closing bracket '{char}'"
            opening = stack.pop()
            if bracket_pairs[opening] != char:
                return False, f"Mismatched brackets: '{opening}' and '{char}'"

    if stack:
        unmatched = stack[-1]
        return False, f"Unmatched opening bracket '{unmatched}'"

    # Check non-empty content (more than just the type declaration)
    lines = [line.strip() for line in code.strip().split("\n") if line.strip()]
    if len(lines) < 2:
        return False, "Diagram has no content beyond the type declaration"

    return True, None


async def mermaid_renderer(
    message: str,
    diagram_type: str | None,
    rotator: LLMProviderRotator,
) -> MermaidResult:
    """Generate Mermaid.js diagram code from a user request.

    Auto-detects or uses the specified diagram type, builds a prompt with
    Mermaid.js syntax rules, calls the LLM to generate code, and validates
    the output.

    Args:
        message: User message describing what to diagram.
        diagram_type: Specific diagram type to use, or None for auto-detection.
            Must be one of: "flowchart", "sequence", "classDiagram".
        rotator: LLM provider rotator instance for making LLM calls.

    Returns:
        MermaidResult with the generated code, diagram type, validity status,
        and error message if validation failed.
    """
    # Step 1: Determine diagram type
    valid_types = ("flowchart", "sequence", "classDiagram")

    if diagram_type is not None and diagram_type in valid_types:
        resolved_type: Literal["flowchart", "sequence", "classDiagram"] = diagram_type  # type: ignore[assignment]
    else:
        resolved_type = _detect_diagram_type(message)

    # Step 2: Build prompt with Mermaid.js syntax rules
    system_prompt = _build_system_prompt(resolved_type)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Create a Mermaid.js {resolved_type} diagram that visualizes the key concepts, structure, and relationships of this topic:\n\n{message}\n\nRemember: diagram the SUBJECT MATTER itself, not the process of creating it."},
    ]

    # Step 3: Call LLM to generate diagram code
    try:
        response = await rotator.invoke(messages)
    except Exception as e:
        return MermaidResult(
            code="",
            diagram_type=resolved_type,
            is_valid=False,
            error=f"LLM call failed: {str(e)}",
        )

    # Step 4: Extract Mermaid code from response
    code = _extract_mermaid_code(response)

    if not code:
        return MermaidResult(
            code="",
            diagram_type=resolved_type,
            is_valid=False,
            error="LLM returned empty response",
        )

    # Step 5: Validate diagram type keyword
    keyword_valid, keyword_error = _validate_diagram_type_keyword(code, resolved_type)
    if not keyword_valid:
        return MermaidResult(
            code=code,
            diagram_type=resolved_type,
            is_valid=False,
            error=keyword_error,
        )

    # Step 6: Basic structural validation
    structure_valid, structure_error = _validate_structure(code)
    if not structure_valid:
        return MermaidResult(
            code=code,
            diagram_type=resolved_type,
            is_valid=False,
            error=structure_error,
        )

    return MermaidResult(
        code=code,
        diagram_type=resolved_type,
        is_valid=True,
        error=None,
    )
