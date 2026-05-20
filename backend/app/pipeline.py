"""Multi-agent pipeline: Supervisor → Math Solver → Manim Agent → Linter."""

import asyncio
import json
import logging
import re
import traceback
from typing import AsyncGenerator

from app.services.provider_rotator import LLMProviderRotator

# File logger for debugging
logger = logging.getLogger("pipeline")
logger.setLevel(logging.DEBUG)
_fh = logging.FileHandler("pipeline_debug.log", mode="a", encoding="utf-8")
_fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(_fh)

# ============ PROMPTS ============

FIX_CODE_PROMPT = """You are a JavaScript code fixer for manim-web. The code below crashed with the given error. Fix it and return ONLY the corrected code. No explanations.

RULES:
- scene is pre-created. Do NOT create new Scene().
- Do NOT use import or require().
- Do NOT use Python syntax.
- Use x*x instead of x**2.
- Use new Text({ text: "..." }) not Text("...").
- Use [x, y, 0] arrays for positions, not UP/DOWN objects.
- All scene.play() and scene.wait() need await.

CODE:
{code}

ERROR:
{error}

Return ONLY the fixed JavaScript code:"""

SUPERVISOR_PROMPT = """You are a routing supervisor. Analyze the user's question and output a single line with your decision.

FORMAT (one line, pipe-separated):
MATH=yes|VIZ=2D_GRAPH|DIAGRAM=no|SUMMARY=Description

FIELDS:
- MATH: yes/no
- VIZ: 3D / 2D_GRAPH / LINEAR_ALGEBRA / DISCRETE_MATH / NONE
- DIAGRAM: yes/no
- SUMMARY: Brief description (1 sentence)

RULES:
- 3D: sphere, surface, 3D space, torus, solid geometry
- 2D_GRAPH: function graphs, parabola, line, intersection, tangent, integral
- LINEAR_ALGEBRA: vector, matrix, transformation, eigenvalue
- DISCRETE_MATH: graph theory, tree, automata, combinatorics
- NONE: no animation needed

DIAGRAM=yes when: user asks for flowchart, process diagram, architecture, sequence, quy trình, sơ đồ, workflow, system design, JWT flow, API flow, etc. These use Mermaid.js (static), NOT manim animation.

CRITICAL DISTINCTION:
- "vẽ đồ thị hàm số" → VIZ=2D_GRAPH, DIAGRAM=no (math graph = animation)
- "tạo diagram quy trình" → VIZ=NONE, DIAGRAM=yes (process flow = Mermaid)
- "sơ đồ JWT" → VIZ=NONE, DIAGRAM=yes (architecture = Mermaid)
- "biểu diễn vector" → VIZ=LINEAR_ALGEBRA, DIAGRAM=no (math viz = animation)"""


MATH_SOLVER_PROMPT = """You are a math tutor. Solve the given problem step by step.
Output ONLY the solution text. No JSON, no code blocks.
Use \\( ... \\) for inline math and \\[ ... \\] for display math.
Be educational and clear. Use Vietnamese if the question is in Vietnamese."""


MANIM_2D_PROMPT = """You generate manim-web JavaScript code for 2D function graphs.
CRITICAL: The environment is JavaScript, NOT Python. You must ONLY use the exact API listed below. Do not invent functions.

ENVIRONMENT:
- `scene` is already initialized. Do not create it.
- Output ONLY valid JavaScript code. No explanations, no markdown fences (```).

STRICT API LIST:
1. Axes: `const axes = new Axes({ xRange: [-5, 5, 1], yRange: [-5, 5, 1] });`
2. Plotting: `const graph = axes.plot((x) => x*x, { color: BLUE });` (Math.pow or x*x is allowed, DO NOT use x**2)
3. Coordinates: `const pt = axes.c2p(x, y);` (Use this to convert math coords to screen coords)
4. Dot: `const dot = new Dot({ point: axes.c2p(1, 1), color: RED });`
5. Text: `const label = new Text({ text: "y = x^2", color: YELLOW });`
6. Position: `label.shift([0, 1, 0]);`
7. Animation: `await scene.play(new Create(obj));`
8. Timing: `await scene.wait(1);`

VALID COLORS: RED, BLUE, GREEN, YELLOW, WHITE, PURPLE

BANNED SYNTAX: Python lambda, x**2, new Function(), import, new Scene(), FunctionGraph, require().

EXAMPLE EXPECTED OUTPUT:
const axes = new Axes({ xRange: [-4, 4], yRange: [-1, 10] });
await scene.play(new Create(axes));
const func = axes.plot((x) => x*x, { color: BLUE });
const label = new Text({ text: "y = x^2", color: YELLOW });
label.shift([2, 5, 0]);
await scene.play(new Create(func), new Create(label));
await scene.wait(2);"""


MANIM_3D_PROMPT = """You generate manim-web JavaScript code for 3D visualizations.
CRITICAL: The environment is JavaScript, NOT Python. You must ONLY use the exact API listed below.

ENVIRONMENT:
- `scene` is already initialized. Do not create it.
- Output ONLY valid JavaScript code. No explanations, no markdown fences (```).

STRICT API LIST:
1. Axes: `const axes = new ThreeDAxes({ xRange: [-3,3], yRange: [-3,3], zRange: [-3,3] });`
2. Sphere: `const sphere = SurfacePresets.sphere(1.5, { color: BLUE, opacity: 0.8, wireframe: true });`
3. Custom Surface: `const surf = new Surface3D({ uRange: [0, 3.14], vRange: [0, 6.28], func: (u,v) => [Math.cos(u), Math.sin(v), u], color: RED, opacity: 0.5 });`
4. Dot 3D: `const dot = new Dot3D({ point: [1, 1, 1], color: YELLOW });`
5. Camera: `scene.beginAmbientCameraRotation({ rate: 0.3 });`
6. Animation: `await scene.play(new Create(obj));`

BANNED SYNTAX: new Sphere(), new Plane(), new Axes() (use ThreeDAxes instead), Dot (use Dot3D instead), Python syntax, import, require().

EXAMPLE EXPECTED OUTPUT:
const axes = new ThreeDAxes({ xRange: [-3, 3], yRange: [-3, 3], zRange: [-3, 3] });
await scene.play(new Create(axes));
scene.beginAmbientCameraRotation({ rate: 0.2 });
const sphere = SurfacePresets.sphere(2, { color: RED, opacity: 0.6, wireframe: false });
await scene.play(new Create(sphere));
await scene.wait(3);"""


MANIM_LINALG_PROMPT = """You generate manim-web JavaScript code for linear algebra.
Output ONLY the code. No explanations, no JSON, no markdown fences.

AVAILABLE: NumberPlane, Arrow, Line, Dot, Text, VGroup
- new NumberPlane({ xRange: [-5,5], yRange: [-5,5] })
- new Arrow({ start: [0,0,0], end: [x,y,0], color: RED })

BANNED: new Matrix(), Python syntax, import, new Scene()"""


MANIM_DISCRETE_PROMPT = """You generate manim-web JavaScript code for discrete math (graphs, trees).
CRITICAL: The environment is JavaScript, NOT Python. Do NOT invent `Graph` or `Tree` classes. Build them manually using Circles and Lines.

ENVIRONMENT:
- `scene` is already initialized.
- Output ONLY valid JavaScript code. No explanations, no markdown fences.

STRICT API LIST:
1. Node: `const node = new Circle({ radius: 0.4, color: WHITE }).shift([x, y, 0]);`
2. Text: `const label = new Text({ text: "A", color: YELLOW }).shift([x, y, 0]);`
3. Edge: `const edge = new Line({ start: [x1, y1, 0], end: [x2, y2, 0], color: BLUE });`
4. Grouping: `const group = new VGroup(node, label);`
5. Animation: `await scene.play(new Create(obj));`

STRATEGY (MUST FOLLOW):
- Step 1: Calculate coordinates for all nodes FIRST. For a circular layout of N nodes: x = 2.5 * Math.cos(angle), y = 2.5 * Math.sin(angle).
- Step 2: Draw ALL edges (Lines) connecting the centers of the coordinates.
- Step 3: Draw ALL nodes (Circles) on top of the edges.
- Step 4: Draw ALL labels (Texts) inside the nodes.

BANNED: new Graph(), new Tree(), import, require(), Python syntax.

EXAMPLE EXPECTED OUTPUT:
const posA = [-2, 0, 0];
const posB = [2, 0, 0];
const edge = new Line({ start: posA, end: posB, color: WHITE });
const nodeA = new Circle({ radius: 0.5, color: BLUE }).shift(posA);
const nodeB = new Circle({ radius: 0.5, color: RED }).shift(posB);
await scene.play(new Create(edge));
await scene.play(new Create(nodeA), new Create(nodeB));"""


# ============ HELPERS ============


async def fix_manim_code(code: str, error: str, rotator: LLMProviderRotator) -> str:
    """Call LLM to fix broken manim-web code based on the runtime error."""
    logger.info(f"[FIX_CODE] Fixing code. Error: {error[:100]}")
    prompt = FIX_CODE_PROMPT.replace("{code}", code).replace("{error}", error)
    fixed = await rotator.invoke([
        {"role": "system", "content": prompt},
        {"role": "user", "content": "Fix the code above."},
    ])
    fixed = _linter_fix_code(fixed)
    logger.info(f"[FIX_CODE] Fixed code[:200]: {fixed[:200]}")
    return fixed

def _parse_supervisor(response: str) -> dict:
    """Parse supervisor response like: MATH=yes|VIZ=2D_GRAPH|DIAGRAM=no|SUMMARY=..."""
    result = {"math": False, "viz": "NONE", "diagram": False, "summary": ""}
    for part in response.strip().split("|"):
        if "=" in part:
            key, val = part.split("=", 1)
            key = key.strip().upper()
            val = val.strip()
            if key == "MATH":
                result["math"] = val.lower() == "yes"
            elif key == "VIZ":
                result["viz"] = val.upper()
            elif key == "DIAGRAM":
                result["diagram"] = val.lower() == "yes"
            elif key == "SUMMARY":
                result["summary"] = val
    return result


def _get_manim_prompt(viz_type: str) -> str:
    mapping = {
        "3D": MANIM_3D_PROMPT,
        "2D_GRAPH": MANIM_2D_PROMPT,
        "LINEAR_ALGEBRA": MANIM_LINALG_PROMPT,
        "DISCRETE_MATH": MANIM_DISCRETE_PROMPT,
    }
    return mapping.get(viz_type, MANIM_2D_PROMPT)


def _get_manim_node_id(viz_type: str) -> str:
    mapping = {
        "3D": "manim_3d",
        "2D_GRAPH": "manim_2d",
        "LINEAR_ALGEBRA": "manim_linalg",
        "DISCRETE_MATH": "manim_discrete",
    }
    return mapping.get(viz_type, "manim_2d")


def _linter_fix_code(code: str) -> str:
    """Deterministic code fixes."""
    code = code.strip()
    # Remove markdown fences
    if code.startswith("```"):
        lines = code.split("\n")
        code = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    # Remove require() statements
    code = re.sub(r"const\s+\w+\s*=\s*require\([^)]+\)\s*;?\n?", "", code)
    # Remove class ... extends Scene wrapper
    code = re.sub(r"class\s+\w+\s+extends\s+Scene\s*\{", "", code)
    # Remove constructor() { super(); ... }
    code = re.sub(r"constructor\s*\(\)\s*\{[^}]*super\(\)[^}]*\}", "", code)
    # Remove trailing } that closed the class
    if code.rstrip().endswith("}"):
        code = code.rstrip()[:-1]
    # Remove import statements
    code = re.sub(r"import\s+.*?from\s+['\"].*?['\"]\s*;?\n?", "", code)
    # Fix prefixes
    code = re.sub(r'\bManim\.', '', code)
    code = re.sub(r'\bmanim\.', '', code)
    code = re.sub(r'new\s+manim\.', 'new ', code)
    # Fix F'(x) → F′(x) (unicode prime)
    code = re.sub(r"(\w)'(\()", lambda m: m.group(1) + '\u2032' + m.group(2), code)
    # Remove this. prefix (from class-based code)
    code = re.sub(r'\bthis\.', '', code)
    return code.strip()


def _node_event(node: str, status: str, model: str | None = None, detail: str | None = None) -> str:
    return f"data: {json.dumps({'type': 'node_update', 'node': node, 'status': status, 'model': model, 'detail': detail})}\n\n"


# ============ PIPELINE ============

async def run_pipeline(message: str, rotator: LLMProviderRotator) -> AsyncGenerator[str, None]:
    """Run the full multi-agent pipeline, yielding SSE events."""
    logger.info("=" * 60)
    logger.info(f"NEW REQUEST: {message[:100]}")
    logger.info("=" * 60)

    # === STEP 1: SUPERVISOR ===
    yield _node_event("supervisor", "running", detail="Analyzing question...")
    logger.info("[SUPERVISOR] Calling LLM...")

    try:
        supervisor_response = await rotator.invoke([
            {"role": "system", "content": SUPERVISOR_PROMPT},
            {"role": "user", "content": message},
        ])
        logger.info(f"[SUPERVISOR] Response: {supervisor_response[:200]}")
    except Exception as e:
        logger.error(f"[SUPERVISOR] ERROR: {traceback.format_exc()}")
        yield _node_event("supervisor", "error", detail=str(e)[:100])
        supervisor_response = "MATH=yes|VIZ=2D_GRAPH|DIAGRAM=no|SUMMARY=Fallback"

    routing = _parse_supervisor(supervisor_response)
    label = f"{rotator.last_provider_used}/{rotator.last_model_used}" if rotator.last_provider_used else "unknown"
    logger.info(f"[SUPERVISOR] Routing: {routing} | Model: {label}")

    yield _node_event("supervisor", "success", model=label,
                      detail=f"MATH={routing['math']} VIZ={routing['viz']} DIAGRAM={routing['diagram']}")

    # === STEP 2: MATH SOLVER ===
    yield _node_event("math_solver", "running", detail="Solving...")
    logger.info("[MATH_SOLVER] Calling LLM...")

    solver_text = ""
    try:
        solver_text = await rotator.invoke([
            {"role": "system", "content": MATH_SOLVER_PROMPT},
            {"role": "user", "content": message},
        ])
        label = f"{rotator.last_provider_used}/{rotator.last_model_used}" if rotator.last_provider_used else "unknown"
        logger.info(f"[MATH_SOLVER] Success | Model: {label} | Response[:200]: {solver_text[:200]}")
        yield _node_event("math_solver", "success", model=label, detail=f"{solver_text[:80]}...")
    except Exception as e:
        logger.error(f"[MATH_SOLVER] ERROR: {traceback.format_exc()}")
        yield _node_event("math_solver", "error", detail=str(e)[:100])
        solver_text = f"Error solving: {str(e)[:50]}"

    # === STEP 3: MANIM AGENT ===
    manim_code = None
    if routing["viz"] != "NONE":
        viz_type = routing["viz"]
        manim_node = _get_manim_node_id(viz_type)
        manim_prompt = _get_manim_prompt(viz_type)

        yield _node_event("manim_agent", "running", detail=f"Routing to {viz_type}...")
        yield _node_event(manim_node, "running", detail="Generating code...")
        logger.info(f"[MANIM_AGENT] Calling LLM for {viz_type}...")

        try:
            raw_code = await rotator.invoke([
                {"role": "system", "content": manim_prompt},
                {"role": "user", "content": f"Visualize this:\n{solver_text}\n\nOriginal question: {message}"},
            ])
            label = f"{rotator.last_provider_used}/{rotator.last_model_used}" if rotator.last_provider_used else "unknown"
            logger.info(f"[MANIM_AGENT] Success | Model: {label} | Code[:200]: {raw_code[:200]}")
            yield _node_event(manim_node, "success", model=label, detail="Code generated")
            yield _node_event("manim_agent", "success", detail=f"Used {viz_type} agent")
            manim_code = raw_code
        except Exception as e:
            logger.error(f"[MANIM_AGENT] ERROR: {traceback.format_exc()}")
            yield _node_event(manim_node, "error", detail=str(e)[:100])
            yield _node_event("manim_agent", "error", detail=str(e)[:50])

    # === STEP 3B: DIAGRAM (Mermaid) ===
    diagram_code = None
    if routing["diagram"]:
        logger.info("[DIAGRAM] Generating Mermaid diagram...")
        try:
            diagram_code = await rotator.invoke([
                {"role": "system", "content": "You generate Mermaid.js diagram code. Output ONLY the Mermaid code. No explanations, no markdown fences. Start with flowchart TD or sequenceDiagram. Use -->|text| for labeled edges (NOT |>). Use simple node IDs without spaces."},
                {"role": "user", "content": f"Create a Mermaid.js diagram for: {message}\n\nContext: {solver_text[:200]}"},
            ])
            # Strip markdown fences if present
            if diagram_code.strip().startswith("```"):
                lines = diagram_code.strip().split("\n")
                diagram_code = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            logger.info(f"[DIAGRAM] Generated: {diagram_code[:200]}")
        except Exception as e:
            logger.error(f"[DIAGRAM] ERROR: {e}")

    # === STEP 4: LINTER (deterministic) ===
    yield _node_event("linter", "running", detail="Validating & assembling...")
    logger.info("[LINTER] Assembling response...")

    try:
        if manim_code:
            manim_code = _linter_fix_code(manim_code)
            logger.info(f"[LINTER] Fixed code[:200]: {manim_code[:200]}")

        blocks = []
        if solver_text:
            blocks.append({"type": "TEXT", "content": solver_text.strip()})
        if manim_code:
            blocks.append({"type": "MANIM", "content": manim_code})
        if diagram_code:
            blocks.append({"type": "DIAGRAM", "content": diagram_code.strip()})
        if not blocks:
            blocks.append({"type": "TEXT", "content": "No result generated."})

        result = {"title": routing["summary"] or "Response", "blocks": blocks}
        json.dumps(result)  # validate
        logger.info(f"[LINTER] Final result: title={result['title']}, blocks={len(blocks)}")
    except Exception as e:
        logger.error(f"[LINTER] ERROR: {traceback.format_exc()}")
        result = {"title": "Response", "blocks": [{"type": "TEXT", "content": solver_text or "Error"}]}

    yield _node_event("linter", "success", detail=f"Assembled {len(result['blocks'])} blocks")

    # === STEP 5: RESPONSE ===
    yield _node_event("response", "success", detail="Delivered to user")
    logger.info("[RESPONSE] Done.")
    yield f"data: {json.dumps({'type': 'result', 'title': result['title'], 'blocks': result['blocks']})}\n\n"
    yield f"data: {json.dumps({'type': 'done'})}\n\n"
