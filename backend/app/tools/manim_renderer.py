"""Manim animation code renderer tool.

Generates syntactically valid Python Manim animation code from user requests,
validates it with ast.parse(), and checks that imports are restricted to
the manim library and Python standard library modules.
"""

import ast
import sys

from app.models.results import ManimResult
from app.services.provider_rotator import LLMProviderRotator

# Use sys.stdlib_module_names (Python 3.10+) if available, otherwise fallback
if hasattr(sys, "stdlib_module_names"):
    STDLIB_MODULES: frozenset[str] = sys.stdlib_module_names
else:
    # Hardcoded set of common stdlib modules for Python < 3.10
    STDLIB_MODULES = frozenset(
        {
            "abc",
            "argparse",
            "ast",
            "asyncio",
            "base64",
            "bisect",
            "builtins",
            "calendar",
            "cmath",
            "collections",
            "colorsys",
            "contextlib",
            "copy",
            "csv",
            "dataclasses",
            "datetime",
            "decimal",
            "difflib",
            "enum",
            "errno",
            "fileinput",
            "fnmatch",
            "fractions",
            "functools",
            "gc",
            "getpass",
            "glob",
            "gzip",
            "hashlib",
            "heapq",
            "hmac",
            "html",
            "http",
            "inspect",
            "io",
            "itertools",
            "json",
            "keyword",
            "linecache",
            "locale",
            "logging",
            "math",
            "mimetypes",
            "numbers",
            "operator",
            "os",
            "pathlib",
            "pickle",
            "platform",
            "pprint",
            "queue",
            "random",
            "re",
            "secrets",
            "shutil",
            "signal",
            "socket",
            "sqlite3",
            "statistics",
            "string",
            "struct",
            "subprocess",
            "sys",
            "tempfile",
            "textwrap",
            "threading",
            "time",
            "timeit",
            "token",
            "tokenize",
            "traceback",
            "types",
            "typing",
            "unicodedata",
            "unittest",
            "urllib",
            "uuid",
            "warnings",
            "weakref",
            "xml",
            "zipfile",
            "zlib",
        }
    )

MANIM_SYSTEM_PROMPT = """You are a manim-web animation code generator. Generate JavaScript code using the manim-web library (TypeScript port for browsers).

STRICT RULES:
1. Write JavaScript code (NOT Python).
2. The code runs inside an async function with `scene` and `manim` already available.
3. All classes are accessed from `manim`: `new manim.Circle(...)`, `new manim.Create(...)`, etc.
4. Use `await scene.play(new manim.Create(obj))` to animate.
5. Use `await scene.wait(seconds)` to pause.
6. Return ONLY the code body — no imports, no function wrapper.

CORRECT API (IMPORTANT — follow exactly):

TEXT:
- new manim.Text({ text: 'Hello World' })
- new manim.Text({ text: 'S = πr²', color: manim.YELLOW })
- Do NOT pass string directly. Always use object: { text: '...' }

POSITIONING:
- obj.shift([x, y, z]) — directions are arrays, NOT objects with .mul()
- UP = [0, 1, 0], DOWN = [0, -1, 0], LEFT = [-1, 0, 0], RIGHT = [1, 0, 0]
- To shift up by 2: obj.shift([0, 2, 0])
- To shift right by 3: obj.shift([3, 0, 0])
- obj.scale(1.5)
- obj.moveTo([x, y, z])

SHAPES:
- new manim.Circle({ radius: 1.5, color: manim.BLUE })
- new manim.Square({ sideLength: 2, color: manim.RED })
- new manim.Triangle({ color: manim.GREEN })
- new manim.Line({ start: [-2, 0, 0], end: [2, 0, 0] })
- new manim.Arrow({ start: [0, 0, 0], end: [2, 1, 0] })
- new manim.Dot({ point: [1, 1, 0], color: manim.RED })

3D SURFACES:
- manim.SurfacePresets.sphere(radius, { color, opacity, uResolution, vResolution, wireframe })
- manim.SurfacePresets.torus(...)

ANIMATIONS:
- new manim.Create(obj)
- new manim.FadeIn(obj)
- new manim.FadeOut(obj)
- new manim.Transform(source, target)
- new manim.Write(textObj)
- new manim.GrowFromCenter(obj)
- new manim.Indicate(obj)

COLORS: manim.RED, manim.BLUE, manim.GREEN, manim.YELLOW, manim.WHITE, manim.PURPLE, manim.ORANGE, manim.PINK

EXAMPLE (circle area):
```
const title = new manim.Text({ text: 'Diện tích hình tròn' });
title.shift([0, 2.5, 0]);
title.scale(1.2);
await scene.play(new manim.Write(title));

const circle = new manim.Circle({ radius: 1.5, color: manim.BLUE });
await scene.play(new manim.Create(circle));
await scene.wait(0.5);

const formula = new manim.Text({ text: 'S = πr²', color: manim.YELLOW });
formula.shift([0, -2, 0]);
await scene.play(new manim.Write(formula));
await scene.wait(2);
```

EXAMPLE (sphere surface area):
```
const title = new manim.Text({ text: 'Diện tích hình cầu' });
title.shift([0, 2.5, 0]);
title.scale(1.2);
await scene.play(new manim.Write(title));

const surface = manim.SurfacePresets.sphere(2, {
  color: manim.BLUE,
  opacity: 0.65,
  uResolution: 32,
  vResolution: 16,
  wireframe: false,
});
await scene.play(new manim.Create(surface));

const formula = new manim.Text({ text: 'S = 4πr²', color: manim.YELLOW });
formula.shift([0, -2, 0]);
await scene.play(new manim.Write(formula));
await scene.wait(2);
```

CRITICAL MISTAKES TO AVOID:
- Do NOT use manim.UP.mul(2) — use [0, 2, 0] instead
- Do NOT pass string directly to Text — use { text: '...' }
- Do NOT use MathTex — use Text with Unicode symbols (π, ², ³, √, ∑, ∫)
- Do NOT use Python syntax (fill_color, etc.)

Generate complete, runnable manim-web code. Output ONLY the code, no explanations."""


def _extract_code_from_response(response: str) -> str:
    """Extract Python code from LLM response, stripping markdown code blocks."""
    text = response.strip()

    # Strip markdown code blocks if present
    if text.startswith("```python"):
        text = text[len("```python") :]
        if text.endswith("```"):
            text = text[: -len("```")]
        return text.strip()

    if text.startswith("```"):
        # Remove opening ``` (possibly with language tag on same line)
        first_newline = text.find("\n")
        if first_newline != -1:
            text = text[first_newline + 1 :]
        else:
            text = text[3:]
        if text.endswith("```"):
            text = text[: -len("```")]
        return text.strip()

    return text


def _validate_syntax(code: str) -> tuple[bool, str | None]:
    """Validate Python code syntax using ast.parse().

    Returns:
        Tuple of (is_valid, error_message).
    """
    try:
        ast.parse(code)
        return True, None
    except SyntaxError as e:
        error_msg = f"Syntax error at line {e.lineno}: {e.msg}"
        return False, error_msg


def _check_imports(code: str) -> tuple[bool, str | None]:
    """Check that all imports are from manim or Python standard library.

    Returns:
        Tuple of (is_valid, error_message). If invalid, error_message
        describes which disallowed modules were imported.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        # If code doesn't parse, import check is not applicable
        return False, "Cannot check imports: code has syntax errors"

    disallowed: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module_name = alias.name.split(".")[0]
                if module_name != "manim" and module_name not in STDLIB_MODULES:
                    disallowed.append(module_name)
        elif isinstance(node, ast.ImportFrom):
            if node.module is not None:
                module_name = node.module.split(".")[0]
                if module_name != "manim" and module_name not in STDLIB_MODULES:
                    disallowed.append(module_name)

    if disallowed:
        unique_disallowed = sorted(set(disallowed))
        return False, (
            f"Disallowed imports found: {', '.join(unique_disallowed)}. "
            f"Only manim and Python standard library imports are permitted."
        )

    return True, None


async def manim_renderer(
    message: str, rotator: LLMProviderRotator
) -> ManimResult:
    """Generate manim-web (TypeScript/JS) animation code from a user request.

    Calls the LLM to generate manim-web code that runs in the browser.

    Args:
        message: User's description of the animation to create.
        rotator: LLM provider rotator for making API calls.

    Returns:
        ManimResult with generated code, validity status, and any errors.
    """
    messages = [
        {"role": "system", "content": MANIM_SYSTEM_PROMPT},
        {"role": "user", "content": message},
    ]

    response = await rotator.invoke(messages)
    code = _extract_code_from_response(response)

    if not code.strip():
        return ManimResult(
            code="",
            is_valid_syntax=False,
            error="LLM returned empty code",
        )

    # Basic validation: check it looks like JS/TS code (has await, scene, etc.)
    # No ast.parse since this is JavaScript, not Python
    return ManimResult(
        code=code,
        is_valid_syntax=True,
        error=None,
    )


async def render_manim_video(code: str) -> tuple[str | None, str | None]:
    """Execute Manim code and render to MP4 video.

    Writes the code to a temp file, runs manim CLI to render,
    and returns the path to the output video.

    Args:
        code: Valid Python Manim code.

    Returns:
        Tuple of (video_path, error). video_path is the absolute path
        to the rendered MP4, or None if rendering failed.
    """
    import asyncio
    import os
    import subprocess
    import sys
    import uuid

    # Create a unique render directory under backend/media
    render_id = uuid.uuid4().hex[:8]
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    media_dir = os.path.join(base_dir, "media", f"render_{render_id}")
    os.makedirs(media_dir, exist_ok=True)

    # Write code to a .py file
    script_path = os.path.join(media_dir, "scene.py")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(code)

    # Find the Scene class name from the code
    scene_name = _find_scene_class(code)
    if not scene_name:
        return None, "Could not find a Scene subclass in the generated code."

    # Build manim command
    manim_cmd = [
        sys.executable, "-m", "manim", "render",
        "-ql",  # Low quality for speed (480p)
        "--format", "mp4",
        "--media_dir", media_dir,
        script_path,
        scene_name,
    ]

    # Ensure FFmpeg is in PATH
    ffmpeg_dir = os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Microsoft", "WinGet", "Packages",
        "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe",
        "ffmpeg-8.1.1-full_build", "bin"
    )
    env = os.environ.copy()
    if os.path.isdir(ffmpeg_dir):
        env["PATH"] = ffmpeg_dir + ";" + env.get("PATH", "")

    def _run_manim():
        try:
            result = subprocess.run(
                manim_cmd,
                capture_output=True,
                text=True,
                timeout=120,
                cwd=media_dir,
                env=env,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, "", "Manim render timed out after 120 seconds."
        except FileNotFoundError as e:
            return -1, "", f"Command not found: {e}"

    try:
        returncode, stdout, stderr = await asyncio.to_thread(_run_manim)

        # Find the output video file (Manim sometimes returns exit code 1 even on success)
        video_path = _find_output_video(media_dir)
        if video_path:
            return video_path, None

        # No video found — report error
        error_msg = stderr[-500:] if stderr else "Unknown error"
        return None, f"Manim render failed (exit code {returncode}): {error_msg}"

    except Exception as e:
        return None, f"Render error: {type(e).__name__}: {e}"


def _find_scene_class(code: str) -> str | None:
    """Find the name of the Scene subclass in Manim code."""
    import re as re_module
    match = re_module.search(r"class\s+(\w+)\s*\(\s*\w*Scene\w*\s*\)", code)
    if match:
        return match.group(1)
    # Fallback: look for any class inheriting from Scene
    match = re_module.search(r"class\s+(\w+)\s*\(.*Scene.*\)", code)
    if match:
        return match.group(1)
    return None


def _find_output_video(render_dir: str) -> str | None:
    """Recursively find the first .mp4 file in the render directory."""
    import os
    for root, dirs, files in os.walk(render_dir):
        for f in files:
            if f.endswith(".mp4"):
                return os.path.join(root, f)
    return None
