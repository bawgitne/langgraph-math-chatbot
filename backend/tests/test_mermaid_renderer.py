"""Unit tests for the Mermaid Renderer tool."""

import pytest

from app.tools.mermaid_renderer import (
    _detect_diagram_type,
    _extract_mermaid_code,
    _validate_diagram_type_keyword,
    _validate_structure,
    mermaid_renderer,
)


class TestDetectDiagramType:
    """Tests for auto-detection of diagram type from user message."""

    def test_detects_sequence_keywords(self):
        assert _detect_diagram_type("show the sequence of API calls") == "sequence"
        assert _detect_diagram_type("interaction between services") == "sequence"

    def test_detects_class_keywords(self):
        assert _detect_diagram_type("show class hierarchy") == "classDiagram"
        assert _detect_diagram_type("inheritance between objects") == "classDiagram"

    def test_detects_flowchart_keywords(self):
        assert _detect_diagram_type("show the process flow") == "flowchart"
        assert _detect_diagram_type("decision workflow steps") == "flowchart"

    def test_defaults_to_flowchart_when_no_keywords(self):
        assert _detect_diagram_type("draw something cool") == "flowchart"
        assert _detect_diagram_type("hello world") == "flowchart"


class TestExtractMermaidCode:
    """Tests for extracting Mermaid code from LLM responses."""

    def test_plain_code_returned_as_is(self):
        code = "flowchart TD\n    A --> B"
        assert _extract_mermaid_code(code) == code

    def test_strips_mermaid_code_block(self):
        response = "```mermaid\nflowchart TD\n    A --> B\n```"
        assert _extract_mermaid_code(response) == "flowchart TD\n    A --> B"

    def test_strips_generic_code_block(self):
        response = "```\nsequenceDiagram\n    A->>B: Hello\n```"
        assert _extract_mermaid_code(response) == "sequenceDiagram\n    A->>B: Hello"

    def test_strips_surrounding_whitespace(self):
        response = "  \n  flowchart TD\n    A --> B  \n  "
        assert _extract_mermaid_code(response) == "flowchart TD\n    A --> B"


class TestValidateDiagramTypeKeyword:
    """Tests for diagram type keyword validation."""

    def test_valid_flowchart_keyword(self):
        is_valid, error = _validate_diagram_type_keyword("flowchart TD\n    A --> B", "flowchart")
        assert is_valid is True
        assert error is None

    def test_valid_graph_keyword_for_flowchart(self):
        is_valid, error = _validate_diagram_type_keyword("graph LR\n    A --> B", "flowchart")
        assert is_valid is True
        assert error is None

    def test_valid_sequence_keyword(self):
        is_valid, error = _validate_diagram_type_keyword("sequenceDiagram\n    A->>B: Hi", "sequence")
        assert is_valid is True
        assert error is None

    def test_valid_class_keyword(self):
        is_valid, error = _validate_diagram_type_keyword("classDiagram\n    class A", "classDiagram")
        assert is_valid is True
        assert error is None

    def test_invalid_keyword_returns_error(self):
        is_valid, error = _validate_diagram_type_keyword("sequenceDiagram\n    A->>B: Hi", "flowchart")
        assert is_valid is False
        assert error is not None
        assert "flowchart" in error or "graph" in error


class TestValidateStructure:
    """Tests for basic structural validation."""

    def test_valid_flowchart_structure(self):
        code = "flowchart TD\n    A[Start] --> B[End]"
        is_valid, error = _validate_structure(code)
        assert is_valid is True
        assert error is None

    def test_unmatched_opening_bracket(self):
        code = "flowchart TD\n    A[Start --> B"
        is_valid, error = _validate_structure(code)
        assert is_valid is False
        assert "Unmatched" in error

    def test_unmatched_closing_bracket(self):
        code = "flowchart TD\n    A] --> B"
        is_valid, error = _validate_structure(code)
        assert is_valid is False
        assert "Unmatched" in error

    def test_empty_content_after_declaration(self):
        code = "flowchart TD"
        is_valid, error = _validate_structure(code)
        assert is_valid is False
        assert "no content" in error

    def test_valid_sequence_structure(self):
        code = "sequenceDiagram\n    Alice->>Bob: Hello\n    Bob-->>Alice: Hi"
        is_valid, error = _validate_structure(code)
        assert is_valid is True
        assert error is None


class TestMermaidRenderer:
    """Integration tests for the mermaid_renderer function."""

    @pytest.mark.asyncio
    async def test_returns_valid_result_with_specified_type(self):
        """Test that specifying a diagram type uses it directly."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return "flowchart TD\n    A[Start] --> B[Process] --> C[End]"

        result = await mermaid_renderer("draw a simple flow", "flowchart", MockRotator())
        assert result.diagram_type == "flowchart"
        assert result.is_valid is True
        assert result.error is None
        assert "flowchart" in result.code

    @pytest.mark.asyncio
    async def test_auto_detects_sequence_type(self):
        """Test auto-detection picks sequence for relevant keywords."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return "sequenceDiagram\n    Alice->>Bob: Hello\n    Bob-->>Alice: Hi"

        result = await mermaid_renderer("show the sequence of API calls", None, MockRotator())
        assert result.diagram_type == "sequence"
        assert result.is_valid is True

    @pytest.mark.asyncio
    async def test_handles_llm_failure(self):
        """Test graceful handling when LLM call fails."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                raise RuntimeError("Provider unavailable")

        result = await mermaid_renderer("draw a flow", "flowchart", MockRotator())
        assert result.is_valid is False
        assert result.error is not None
        assert "LLM call failed" in result.error

    @pytest.mark.asyncio
    async def test_handles_empty_response(self):
        """Test handling of empty LLM response."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return ""

        result = await mermaid_renderer("draw a flow", "flowchart", MockRotator())
        assert result.is_valid is False
        assert "empty response" in result.error

    @pytest.mark.asyncio
    async def test_handles_wrong_diagram_type_in_response(self):
        """Test detection of wrong diagram type keyword in response."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return "sequenceDiagram\n    A->>B: Hello"

        result = await mermaid_renderer("draw a flow", "flowchart", MockRotator())
        assert result.is_valid is False
        assert result.error is not None

    @pytest.mark.asyncio
    async def test_strips_markdown_code_blocks(self):
        """Test that markdown code blocks are stripped from LLM response."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return "```mermaid\nclassDiagram\n    class Animal {\n        +name string\n    }\n```"

        result = await mermaid_renderer("show class hierarchy", "classDiagram", MockRotator())
        assert result.is_valid is True
        assert result.diagram_type == "classDiagram"
        assert "```" not in result.code

    @pytest.mark.asyncio
    async def test_invalid_structure_detected(self):
        """Test that structural issues are caught."""

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return "flowchart TD\n    A[Start --> B[End]"

        result = await mermaid_renderer("draw a flow", "flowchart", MockRotator())
        assert result.is_valid is False
        assert result.error is not None
