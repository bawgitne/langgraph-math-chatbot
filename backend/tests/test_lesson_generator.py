"""Tests for structured lesson response parsing."""

import pytest

from app.lesson_generator import generate_lesson


class FakeRotator:
    def __init__(self, response: str):
        self.response = response

    async def invoke(self, messages):
        return self.response


@pytest.mark.asyncio
async def test_generate_lesson_parses_template_literal_manim_content():
    raw_response = """
{
  "title": "Solving the Manim Error",
  "blocks": [
    {
      "type": "TEXT",
      "content": "The error message indicates that `Manim` is not defined."
    },
    {
      "type": "MANIM",
      "content": `
const axes = new manim.Axes({ x_range: [-3, 3], y_range: [-1, 10] });
scene.add(axes);
`
    }
  ]
}
"""

    result = await generate_lesson("fix manim", FakeRotator(raw_response))

    assert result["title"] == "Solving the Manim Error"
    assert len(result["blocks"]) == 2
    assert result["blocks"][1]["type"] == "MANIM"
    assert "new manim.Axes" in result["blocks"][1]["content"]


@pytest.mark.asyncio
async def test_generate_lesson_parses_outer_json_fence():
    raw_response = """```json
{"title":"Hello","blocks":[{"type":"TEXT","content":"Hi there"}]}
```"""

    result = await generate_lesson("hello", FakeRotator(raw_response))

    assert result == {
        "title": "Hello",
        "blocks": [{"type": "TEXT", "content": "Hi there"}],
    }


@pytest.mark.asyncio
async def test_generate_lesson_parses_triple_quoted_manim_content():
    raw_response = '''
{
  "title": "Derivative Lesson",
  "blocks": [
    {"type": "TEXT", "content": "Differentiate F(x)."},
    {"type": "MANIM", "content": """
const title = new manim.Text({ text: 'F prime' });
title.shift([0, 2, 0]);
await scene.play(new manim.Write(title));
"""}
  ]
}
'''

    result = await generate_lesson("show manim", FakeRotator(raw_response))

    assert result["title"] == "Derivative Lesson"
    assert len(result["blocks"]) == 2
    assert result["blocks"][1]["type"] == "MANIM"
    assert "await scene.play" in result["blocks"][1]["content"]


@pytest.mark.asyncio
async def test_generate_lesson_repairs_escaped_apostrophe():
    raw_response = r'''
{
  "title": "Derivative",
  "blocks": [
    { "type": "TEXT", "content": "F\'(x) = x^2 + 1" },
    { "type": "MANIM", "content": "const text = new manim.Text({ text: 'F\'(x) = f(x)' });\nscene.add(text);" }
  ]
}
'''

    result = await generate_lesson("show derivative", FakeRotator(raw_response))

    assert result["title"] == "Derivative"
    assert len(result["blocks"]) == 2
    assert result["blocks"][0]["content"] == "F'(x) = x^2 + 1"
    assert "F'(x) = f(x)" in result["blocks"][1]["content"]
