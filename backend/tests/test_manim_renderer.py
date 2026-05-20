"""Unit tests for the Manim Renderer tool."""

import pytest

from app.tools.manim_renderer import (
    _check_imports,
    _extract_code_from_response,
    _validate_syntax,
    manim_renderer,
)
from app.models.results import ManimResult


class TestExtractCodeFromResponse:
    """Tests for extracting Python code from LLM responses."""

    def test_plain_code_returned_as_is(self):
        code = "from manim import *\n\nclass MyScene(Scene):\n    def construct(self):\n        pass"
        assert _extract_code_from_response(code) == code

    def test_strips_python_markdown_block(self):
        response = "```python\nfrom manim import *\n\nclass MyScene(Scene):\n    def construct(self):\n        pass\n```"
        expected = "from manim import *\n\nclass MyScene(Scene):\n    def construct(self):\n        pass"
        assert _extract_code_from_response(response) == expected

    def test_strips_generic_markdown_block(self):
        response = "```\nfrom manim import *\n\nclass MyScene(Scene):\n    def construct(self):\n        pass\n```"
        expected = "from manim import *\n\nclass MyScene(Scene):\n    def construct(self):\n        pass"
        assert _extract_code_from_response(response) == expected

    def test_strips_whitespace(self):
        response = "  \n```python\nfrom manim import *\n```\n  "
        result = _extract_code_from_response(response)
        assert result == "from manim import *"


class TestValidateSyntax:
    """Tests for Python syntax validation."""

    def test_valid_code_passes(self):
        code = "from manim import *\n\nclass MyScene(Scene):\n    def construct(self):\n        circle = Circle()\n        self.play(Create(circle))"
        is_valid, error = _validate_syntax(code)
        assert is_valid is True
        assert error is None

    def test_invalid_syntax_fails(self):
        code = "def foo(\n    # missing closing paren"
        is_valid, error = _validate_syntax(code)
        assert is_valid is False
        assert error is not None
        assert "Syntax error" in error

    def test_empty_code_is_valid(self):
        is_valid, error = _validate_syntax("")
        assert is_valid is True
        assert error is None


class TestCheckImports:
    """Tests for import validation."""

    def test_manim_import_star_allowed(self):
        code = "from manim import *"
        is_valid, error = _check_imports(code)
        assert is_valid is True
        assert error is None

    def test_specific_manim_import_allowed(self):
        code = "from manim import Scene, Circle, Create"
        is_valid, error = _check_imports(code)
        assert is_valid is True
        assert error is None

    def test_stdlib_import_allowed(self):
        code = "import math\nimport random\nfrom manim import *"
        is_valid, error = _check_imports(code)
        assert is_valid is True
        assert error is None

    def test_third_party_import_rejected(self):
        code = "import numpy\nfrom manim import *"
        is_valid, error = _check_imports(code)
        assert is_valid is False
        assert "numpy" in error
        assert "Disallowed imports" in error

    def test_multiple_disallowed_imports(self):
        code = "import numpy\nimport pandas\nfrom manim import *"
        is_valid, error = _check_imports(code)
        assert is_valid is False
        assert "numpy" in error
        assert "pandas" in error

    def test_manim_submodule_allowed(self):
        code = "from manim.utils.color import RED"
        is_valid, error = _check_imports(code)
        assert is_valid is True
        assert error is None

    def test_stdlib_submodule_allowed(self):
        code = "from os.path import join\nfrom manim import *"
        is_valid, error = _check_imports(code)
        assert is_valid is True
        assert error is None

    def test_no_imports_is_valid(self):
        code = "x = 1 + 2"
        is_valid, error = _check_imports(code)
        assert is_valid is True
        assert error is None


class TestManimRenderer:
    """Tests for the full manim_renderer function."""

    @pytest.mark.asyncio
    async def test_valid_code_returns_valid_result(self, monkeypatch):
        """Test that valid Manim code from LLM returns a valid ManimResult."""
        valid_code = (
            "```python\n"
            "from manim import *\n\n"
            "class MyScene(Scene):\n"
            "    def construct(self):\n"
            "        circle = Circle()\n"
            "        self.play(Create(circle))\n"
            "```"
        )

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return valid_code

        result = await manim_renderer("Create a circle animation", MockRotator())
        assert isinstance(result, ManimResult)
        assert result.is_valid_syntax is True
        assert result.error is None
        assert "from manim import *" in result.code
        assert "class MyScene(Scene)" in result.code

    @pytest.mark.asyncio
    async def test_invalid_syntax_returns_error(self, monkeypatch):
        """Test that code with syntax errors returns is_valid_syntax=False."""
        invalid_code = "def foo(\n    # broken"

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return invalid_code

        result = await manim_renderer("Create something", MockRotator())
        assert isinstance(result, ManimResult)
        assert result.is_valid_syntax is False
        assert result.error is not None
        assert "Syntax error" in result.error

    @pytest.mark.asyncio
    async def test_disallowed_import_returns_error(self, monkeypatch):
        """Test that code with disallowed imports returns an error."""
        code_with_numpy = (
            "import numpy as np\n"
            "from manim import *\n\n"
            "class MyScene(Scene):\n"
            "    def construct(self):\n"
            "        pass\n"
        )

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                return code_with_numpy

        result = await manim_renderer("Create something", MockRotator())
        assert isinstance(result, ManimResult)
        assert result.is_valid_syntax is True
        assert result.error is not None
        assert "numpy" in result.error

    @pytest.mark.asyncio
    async def test_system_prompt_included_in_messages(self):
        """Test that the system prompt is passed to the rotator."""
        captured_messages = []

        class MockRotator:
            async def invoke(self, messages, **kwargs):
                captured_messages.extend(messages)
                return "from manim import *\n\nclass S(Scene):\n    def construct(self):\n        pass"

        await manim_renderer("Draw a square", MockRotator())
        assert len(captured_messages) == 2
        assert captured_messages[0]["role"] == "system"
        assert "Manim" in captured_messages[0]["content"]
        assert captured_messages[1]["role"] == "user"
        assert captured_messages[1]["content"] == "Draw a square"
