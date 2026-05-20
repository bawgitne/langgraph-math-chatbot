"""Lesson generator — single LLM call that returns structured JSON blocks."""

import json
import re

from pydantic import ValidationError

from app.models.api import LessonResponse
from app.services.provider_rotator import LLMProviderRotator

LESSON_SYSTEM_PROMPT = """You are an educational AI assistant. Respond to the user's question ONLY as a strict, valid JSON object. No markdown code fences (```json), no conversational text outside the JSON.

### OUTPUT FORMAT
{"title": "Short lesson title","blocks": [{ "type": "TEXT", "content": "Markdown with inline $LaTeX$ or display $$LaTeX$$." },{ "type": "MANIM", "content": "Pure manim-web JavaScript animation code..." },{ "type": "DIAGRAM", "content": "Mermaid.js diagram code (e.g., flowchart TD)..." }]}

*Note: Escaped newlines (\\n) must be used inside JSON strings. No literal multiline strings.*

### MANIM-WEB JAVASCRIPT RULES (CRITICAL)
- Environment: Code runs inside an implicit async function. `scene` is pre-created; all classes are pre-imported globally. Do NOT use `import` or `new Scene()`.
- Syntax: Use strict JavaScript (const, let, arrow functions).
- Constructors: All constructors take a single options object: `new Component({ prop: value })`.
- Execution: Always prepend `await` to `scene.play()` and `scene.wait()`.
- Each MANIM block must be 100% SELF-CONTAINED. Do not share variables between blocks.

### STRICTLY BANNED PYTHONISMS (NEVER USE)
- NO Python syntax: `self.play(...)`, `lambda x:`, `def`, `**` for exponents, or pythonic naming `x_range`, `set_color`.
- NO positional arguments without objects: `Text("hello")` or `Circle(1.5)` are FATAL.
- NO direction objects math: `UP * 2` or `RIGHT * 3` will crash.
- NO MathTex or Curve classes.
- NO `new Function('x', '...')` — use arrow functions.

### CODE REFERENCE QUICK-SHEET
- Shapes: `new Circle({ radius: 1.5, color: BLUE })`, `new Dot({ point: [1, 2, 0], color: RED })`
- Text: `new Text({ text: "πr²", color: YELLOW })` (Use Unicode, MathTex does NOT exist)
- Positioning: `obj.shift([x, y, 0])` (Vectors must be literal arrays [x, y, z])
- Functions/Graphs: `new Axes({ xRange: [-3, 3], yRange: [-1, 5] })`, `axes.plot(x => x*x, { color: BLUE })` (Use arrow functions, exponents are `x*x`)
- ValueTracker: Use camelCase methods: `tracker.getValue()`, `tracker.setValue(5)`
- Grouping: `new VGroup(obj1, obj2)`
- Lines: `new Line({ start: [0, 0, 0], end: [3, 2, 0], color: RED })`
- Animations: `new Create(obj)`, `new FadeIn(obj)`, `new FadeOut(obj)`, `new Transform(a, b)`, `new Write(textObj)`, `new GrowFromCenter(obj)`, `new Indicate(obj)`
- Colors: RED, BLUE, GREEN, YELLOW, WHITE, PURPLE, ORANGE, PINK, BLACK

### 3D RULES (CRITICAL — when visualizing 3D objects)
- For 3D: use ThreeDAxes (NOT Axes). Axes is 2D ONLY.
- For 3D points: use Dot3D (NOT Dot). Dot is 2D ONLY.
- For 3D lines: use Line3D (NOT Line).
- For spheres: use SurfacePresets.sphere(radius, { color, opacity })
- For planes: use Surface3D({ uRange, vRange, func: (u,v) => [u, v, z_expr], color, opacity })
- BANNED in 3D: new Plane(...), new Sphere(...), new Axes({ zRange }), new Dot({ point: [x,y,z] })

### MANIM EXAMPLE (2D)
const axes = new Axes({ xRange: [-3, 3], yRange: [-1, 10] });\\nawait scene.play(new Create(axes));\\nconst graph = axes.plot(x => x * x, { color: BLUE });\\nawait scene.play(new Create(graph));\\nconst label = new Text({ text: 'f(x) = x²', color: YELLOW });\\nlabel.shift([2, 8, 0]);\\nawait scene.play(new Write(label));\\nawait scene.wait(2);

### MANIM EXAMPLE (3D)
const axes = new ThreeDAxes({ xRange: [-3,3], yRange: [-3,3], zRange: [-3,3] });\\nawait scene.play(new Create(axes));\\nconst sphere = SurfacePresets.sphere(2, { color: BLUE, opacity: 0.6 });\\nawait scene.play(new Create(sphere));\\nawait scene.wait(2);

### DIAGRAM RULES
- Valid Mermaid.js code (flowchart TD, sequenceDiagram, classDiagram)
- Start with diagram type keyword
- Use -->|text| for labeled edges (NOT |>)

### CONTENT STRATEGY
- Simple questions (greetings, chat): 1 TEXT block only
- Math/science questions: TEXT explaining approach + MANIM for visualization + TEXT for conclusion
- System/architecture questions: TEXT + DIAGRAM blocks
- Always start with a TEXT block
"""


def _strip_outer_code_fence(text: str) -> str:
    """Remove a markdown fence only when it wraps the whole response."""
    stripped = text.strip()
    match = re.fullmatch(r"```(?:json)?\s*\n(?P<body>.*)\n```", stripped, re.DOTALL)
    return match.group("body").strip() if match else stripped


def _extract_json_text(text: str) -> str:
    """Return the most likely JSON object substring from an LLM response."""
    text = _strip_outer_code_fence(text)
    
    # Also try to extract from inline ```json ... ``` blocks
    inline_match = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
    if inline_match:
        text = inline_match.group(1).strip()
    
    start = text.find("{")
    end = text.rfind("}") + 1
    if start != -1 and end > start:
        return text[start:end]
    return text


def _replace_raw_string_content(match: re.Match[str]) -> str:
    prefix = match.group("prefix")
    content = match.group("content")
    return f'{prefix}{json.dumps(content)}'


def _repair_common_lesson_json(text: str) -> str:
    """Repair common non-JSON shapes models emit for code-heavy blocks."""
    text = text.replace("\\'", "'")
    
    # Fix raw newlines inside JSON string values (between quotes)
    # This handles cases where LLM puts actual newlines in "content": "...\n..."
    # We need to escape them as \\n for valid JSON
    lines = text.split('\n')
    repaired_lines = []
    in_string = False
    for line in lines:
        # Count unescaped quotes to track if we're inside a string
        quote_count = 0
        i = 0
        while i < len(line):
            if line[i] == '"' and (i == 0 or line[i-1] != '\\'):
                quote_count += 1
            i += 1
        
        if in_string:
            # We're continuing a string from previous line
            # This line should be joined with \\n
            repaired_lines[-1] += '\\n' + line.replace('"', '\\"') if quote_count % 2 == 0 else '\\n' + line
            if quote_count % 2 == 1:
                in_string = False
        else:
            repaired_lines.append(line)
            if quote_count % 2 == 1:
                in_string = True
    
    text = '\n'.join(repaired_lines)
    
    # Fix backtick-quoted content values
    text = re.sub(
        r'(?P<prefix>"content"\s*:\s*)`(?P<content>.*?)`',
        _replace_raw_string_content,
        text,
        flags=re.DOTALL,
    )
    text = re.sub(
        r'(?P<prefix>"content"\s*:\s*)"""(?P<content>.*?)"""',
        _replace_raw_string_content,
        text,
        flags=re.DOTALL,
    )
    text = re.sub(
        r"(?P<prefix>\"content\"\s*:\s*)'''(?P<content>.*?)'''",
        _replace_raw_string_content,
        text,
        flags=re.DOTALL,
    )
    
    # Fix color=RED (Python syntax) → color: RED in JSON
    text = re.sub(r'color=(\w+)', r'color: \1', text)
    
    return text


def _normalize_lesson(result: dict) -> dict:
    """Keep only valid lesson fields and normalize block types."""
    blocks = result.get("blocks")
    if not isinstance(blocks, list):
        raise ValueError("Lesson response is missing blocks")

    normalized_blocks = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type", "TEXT")).upper()
        if block_type == "MERMAID":
            block_type = "DIAGRAM"
        if block_type not in {"TEXT", "MANIM", "DIAGRAM"}:
            block_type = "TEXT"
        normalized_blocks.append(
            {
                "type": block_type,
                "content": str(block.get("content", "")),
            }
        )

    if not normalized_blocks:
        raise ValueError("Lesson response has no valid blocks")

    return {
        "title": str(result.get("title") or "Response"),
        "blocks": normalized_blocks,
    }


def _parse_lesson_response(response: str) -> dict:
    """Parse and validate a lesson response from raw LLM text."""
    text = _extract_json_text(response)
    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        result = json.loads(_repair_common_lesson_json(text))

    return LessonResponse.model_validate(_normalize_lesson(result)).model_dump()


def build_lesson_messages(message: str) -> list[dict]:
    """Build the exact messages sent to the lesson generator model."""
    return [
        {"role": "system", "content": LESSON_SYSTEM_PROMPT},
        {"role": "user", "content": message},
    ]


async def generate_lesson_with_trace(message: str, rotator: LLMProviderRotator) -> dict:
    """Generate a lesson and return the raw AI response plus parsed result."""
    messages = build_lesson_messages(message)
    response = await rotator.invoke(messages)

    try:
        result = _parse_lesson_response(response)
        parse_error = None
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        parse_error = f"{type(exc).__name__}: {exc}"
        result = {
            "title": "Response",
            "blocks": [{"type": "TEXT", "content": response}],
        }

    return {
        "messages": messages,
        "raw_response": response,
        "parse_error": parse_error,
        "result": result,
    }


async def generate_lesson(message: str, rotator: LLMProviderRotator) -> dict:
    """Generate a structured lesson response for the user's message."""
    trace = await generate_lesson_with_trace(message, rotator)
    return trace["result"]
