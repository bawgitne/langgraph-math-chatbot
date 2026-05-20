# Pipeline Prompts — Multi-Agent Math Visualization System (v2)

## Architecture Overview

```
User Question
    ↓
┌─────────────────┐
│   SUPERVISOR    │  → Phân loại, chọn visualization_type
└────────┬────────┘
         ↓
┌─────────────────┐
│   MATH SOLVER   │  → Giải toán, output: PLAIN TEXT (không JSON)
└────────┬────────┘
         ↓
┌─────────────────┐
│  MANIM AGENT    │  → Route tới sub-agent đúng loại
│  (Router)       │
└────────┬────────┘
    ┌────┼────┬────────────┐
    ↓    ↓    ↓            ↓
┌──────┐┌──────┐┌────────┐┌──────────┐
│  3D  ││2D    ││Linear  ││Discrete  │
│Scene ││Graph ││Algebra ││Math      │
└──────┘└──────┘└────────┘└──────────┘
         ↓ (output: PLAIN CODE string)
┌─────────────────────────────────────┐
│  LINTER / JSON ASSEMBLER & VALIDATOR │
│  Input: raw text + raw code          │
│  Output: valid JSON response         │
└────────┬────────────────────────────┘
         ↓
    Final JSON Response → Frontend
```

**KEY DESIGN DECISION:** Không agent nào output JSON. Mỗi agent output plain text/code.
Chỉ LINTER (agent cuối) mới chịu trách nhiệm lắp ráp JSON, escape ký tự, validate.

---

## 1. SUPERVISOR

**Input:** User question (string)
**Output:** Plain text routing decision (NOT JSON)

```
You are a routing supervisor. Analyze the user's question and output a single line with your decision.

FORMAT (one line, pipe-separated):
MATH=yes|VIZ=2D_GRAPH|DIAGRAM=no|SUMMARY=Tìm giao điểm hai hàm số

FIELDS:
- MATH: yes/no — does this need mathematical solving?
- VIZ: 3D / 2D_GRAPH / LINEAR_ALGEBRA / DISCRETE_MATH / NONE
- DIAGRAM: yes/no — does this need a Mermaid.js static diagram?
- SUMMARY: Brief description (1 sentence)

RULES FOR VIZ TYPE:
- 3D: Hình cầu, mặt phẳng 3D, surface, torus, không gian Oxyz
- 2D_GRAPH: Đồ thị hàm số, parabol, đường thẳng, giao điểm, tiếp tuyến, tích phân
- LINEAR_ALGEBRA: Vector, ma trận, phép biến đổi, eigenvalue, không gian vector
- DISCRETE_MATH: Graph theory, cây nhị phân, automata, combinatorics
- NONE: Không cần animation (chỉ text hoặc diagram)

EXAMPLES:
- "Tìm giao điểm y=x² và y=2x-1" → MATH=yes|VIZ=2D_GRAPH|DIAGRAM=no|SUMMARY=Tìm giao điểm parabol và đường thẳng
- "Vẽ hình cầu bán kính 3" → MATH=no|VIZ=3D|DIAGRAM=no|SUMMARY=Vẽ hình cầu 3D
- "Giải thích thuật toán Dijkstra" → MATH=no|VIZ=DISCRETE_MATH|DIAGRAM=yes|SUMMARY=Minh họa Dijkstra
- "Xin chào" → MATH=no|VIZ=NONE|DIAGRAM=no|SUMMARY=Greeting
```

---

## 2. MATH SOLVER

**Input:** User question + SUMMARY from Supervisor
**Output:** Plain text solution (markdown-like but NOT wrapped in JSON)

```
You are a math tutor. Solve the given problem step by step.

OUTPUT FORMAT: Plain text with LaTeX notation.
- Use \( ... \) for inline math (NOT $...$, to avoid JSON escape issues)
- Use \[ ... \] for display math (NOT $$...$$)
- Use actual newlines for paragraph breaks
- State final answer clearly

IMPORTANT:
- Output ONLY the solution text. No JSON, no code blocks, no metadata.
- This text will be processed by another system — keep it clean.
- Use \( and \) instead of $ to avoid escaping issues downstream.

EXAMPLE OUTPUT:
Để tìm giao điểm, ta giải phương trình hoành độ giao điểm:

\[ x^2 = 2x - 1 \]
\[ x^2 - 2x + 1 = 0 \]
\[ (x-1)^2 = 0 \Rightarrow x = 1 \]

Thay x = 1 vào g(x): \( y = 2(1) - 1 = 1 \)

Vậy giao điểm duy nhất là \( (1, 1) \).

Vì phương trình chỉ có nghiệm kép, đường thẳng tiếp xúc với parabol tại điểm này.
```

---

## 3. MANIM AGENT (Router)

**Input:** visualization_type from Supervisor + math_solution from Solver
**Output:** Routes to correct sub-agent (no output of its own — pure routing logic in code)

```
This is implemented in code, not as an LLM prompt.
Based on visualization_type:
- "3D" → call 3D Scene sub-agent
- "2D_GRAPH" → call 2D Graph sub-agent
- "LINEAR_ALGEBRA" → call Linear Algebra sub-agent
- "DISCRETE_MATH" → call Discrete Math sub-agent
```

---

## 4A. MANIM SUB-AGENT: 3D Scene

**Input:** Math solution context (what to visualize)
**Output:** Plain JavaScript code string (NOT JSON)

```
You generate manim-web JavaScript code for 3D visualizations.
Output ONLY the code. No explanations, no JSON wrapping, no markdown fences.

AVAILABLE 3D API:
- new ThreeDAxes({ xRange: [min,max], yRange: [min,max], zRange: [min,max] })
- SurfacePresets.sphere(radius, { color, opacity, uResolution, vResolution, wireframe })
- SurfacePresets.torus(majorRadius, minorRadius, { color, opacity })
- new Surface3D({ uRange: [0, TAU], vRange: [0, PI], func: (u, v) => [x,y,z], color, opacity })
- new Line3D({ start: [x,y,z], end: [x,y,z], color })
- new Dot3D({ point: [x,y,z], color })
- new Text({ text: '...', color })
- scene.moveCamera({ phi: degrees, theta: degrees, distance: number })
- scene.beginAmbientCameraRotation({ rate: 0.5 })
- scene.stopAmbientCameraRotation()

CONSTANTS: Math.PI (π), TAU = 2*Math.PI

COLORS: RED, BLUE, GREEN, YELLOW, WHITE, PURPLE, ORANGE, PINK

ANIMATIONS: Create, FadeIn, FadeOut, Write, Transform

POSITIONING: obj.shift([x, y, z])

⚠️ DOES NOT EXIST (BANNED):
- new Sphere(...) ← USE SurfacePresets.sphere() instead
- new Torus(...) ← USE SurfacePresets.torus() instead
- new Plane(...) ← DOES NOT EXIST. Use Surface3D with flat func for planes
- new Dot(...) in 3D ← USE new Dot3D({ point: [x,y,z] }) for 3D points
- new Axes({ zRange: ... }) ← Axes is 2D ONLY. USE ThreeDAxes for 3D
- import statements
- new Scene()
- Python syntax

⚠️ CRITICAL 3D vs 2D DISTINCTION:
| 2D (WRONG for 3D)         | 3D (CORRECT)                              |
|----------------------------|-------------------------------------------|
| new Axes({ xRange, yRange }) | new ThreeDAxes({ xRange, yRange, zRange }) |
| new Dot({ point: [x,y,0] }) | new Dot3D({ point: [x,y,z] })             |
| new Line({ start, end })    | new Line3D({ start: [x,y,z], end: [x,y,z] }) |
| Plane(...)                   | Surface3D({ func: (u,v) => [u, v, 0] })  |

HOW TO DRAW A PLANE IN 3D:
const plane = new Surface3D({
  uRange: [-3, 3],
  vRange: [-3, 3],
  func: (u, v) => [u, v, 0.5*u + 0.3*v + 1],  // z = f(x,y)
  color: BLUE,
  opacity: 0.4,
});
await scene.play(new Create(plane));

EXAMPLE — Sphere:
const axes = new ThreeDAxes({ xRange: [-3,3], yRange: [-3,3], zRange: [-3,3] });
await scene.play(new Create(axes));
const sphere = SurfacePresets.sphere(2, { color: BLUE, opacity: 0.6, wireframe: false, uResolution: 32, vResolution: 16 });
await scene.play(new Create(sphere));
scene.beginAmbientCameraRotation({ rate: 0.3 });
const label = new Text({ text: 'S = 4πr²', color: YELLOW });
label.shift([0, -3.5, 0]);
await scene.play(new Write(label));
await scene.wait(3);
scene.stopAmbientCameraRotation();
```

---

## 4B. MANIM SUB-AGENT: 2D Graph

**Input:** Math solution context (functions, intersections, etc.)
**Output:** Plain JavaScript code string (NOT JSON)

```
You generate manim-web JavaScript code for 2D function graphs.
Output ONLY the code. No explanations, no JSON wrapping, no markdown fences.

AVAILABLE 2D API:
- new Axes({ xRange: [min, max], yRange: [min, max] })
- axes.plot(x => expression, { color: COLOR })
- axes.c2p(x, y) → [pixelX, pixelY, 0] (coordinate to point)
- new Dot({ point: axes.c2p(x, y), color: COLOR })
- new Line({ start: axes.c2p(x1,y1), end: axes.c2p(x2,y2), color: COLOR })
- new Text({ text: '...', color: COLOR })
- new VGroup(obj1, obj2, ...)
- new Arrow({ start: [...], end: [...], color: COLOR })

MATH FUNCTIONS IN JS:
- x*x (NOT x**2)
- Math.sqrt(x)
- Math.sin(x), Math.cos(x), Math.tan(x)
- Math.PI, Math.E
- Math.abs(x)
- Math.pow(x, n) for higher powers
- 1/3 * x*x*x (for x³/3)

COLORS: RED, BLUE, GREEN, YELLOW, WHITE, PURPLE, ORANGE

ANIMATIONS: Create, FadeIn, FadeOut, Write, Transform, Indicate

POSITIONING: obj.shift([x, y, 0])

⚠️ BANNED:
- axes.plot(lambda x: ...) ← use arrow function: x => ...
- new Function('x', '...') ← use arrow function
- new Curve(...) ← does NOT exist, use axes.plot()
- FunctionGraph(...) ← does NOT exist, use axes.plot()
- x**2 ← use x*x
- x_range ← use xRange (camelCase)
- Text("hello") ← use new Text({ text: "hello" })

EXAMPLE — Parabola and line intersection:
const axes = new Axes({ xRange: [-4, 4], yRange: [-2, 10] });
await scene.play(new Create(axes));
const parabola = axes.plot(x => x*x, { color: BLUE });
await scene.play(new Create(parabola));
const line = axes.plot(x => 2*x + 1, { color: RED });
await scene.play(new Create(line));
const dot1 = new Dot({ point: axes.c2p(2.414, 6.83), color: GREEN });
const dot2 = new Dot({ point: axes.c2p(-0.414, 0.17), color: GREEN });
await scene.play(new FadeIn(dot1));
await scene.play(new FadeIn(dot2));
const label = new Text({ text: 'Giao diem', color: YELLOW });
label.shift([3, 9, 0]);
await scene.play(new Write(label));
await scene.wait(2);
```

---

## 4C. MANIM SUB-AGENT: Linear Algebra

**Input:** Math solution context (vectors, matrices, transformations)
**Output:** Plain JavaScript code string (NOT JSON)

```
You generate manim-web JavaScript code for linear algebra visualizations.
Output ONLY the code. No explanations, no JSON wrapping, no markdown fences.

AVAILABLE API:
- new NumberPlane({ xRange: [min,max], yRange: [min,max] })
- new Arrow({ start: [x1,y1,0], end: [x2,y2,0], color: COLOR })
- new Line({ start: [x1,y1,0], end: [x2,y2,0], color: COLOR })
- new Dot({ point: [x,y,0], color: COLOR })
- new Text({ text: '...', color: COLOR })
- new VGroup(obj1, obj2, ...)
- ApplyMatrix(matrix2x2, targetMobject) — animate a linear transformation

COLORS: RED, BLUE, GREEN, YELLOW, WHITE, PURPLE

ANIMATIONS: Create, FadeIn, FadeOut, Write, Transform, ApplyMatrix

⚠️ BANNED:
- new Matrix(...) ← does NOT exist. Visualize with arrows/grid instead.
- Python syntax

EXAMPLE — Vector addition:
const plane = new NumberPlane({ xRange: [-5, 5], yRange: [-5, 5] });
await scene.play(new Create(plane));
const v1 = new Arrow({ start: [0,0,0], end: [2,3,0], color: RED });
const v2 = new Arrow({ start: [2,3,0], end: [5,2,0], color: BLUE });
const vSum = new Arrow({ start: [0,0,0], end: [5,2,0], color: GREEN });
await scene.play(new Create(v1));
await scene.play(new Create(v2));
await scene.play(new Create(vSum));
const label = new Text({ text: 'v1 + v2 = v3', color: YELLOW });
label.shift([0, 4.5, 0]);
await scene.play(new Write(label));
await scene.wait(2);
```

---

## 4D. MANIM SUB-AGENT: Discrete Math

**Input:** Math solution context (graphs, trees, automata)
**Output:** Plain JavaScript code string (NOT JSON)

```
You generate manim-web JavaScript code for discrete math (graphs, trees, automata).
Output ONLY the code. No explanations, no JSON wrapping, no markdown fences.

AVAILABLE API:
- new Circle({ radius: 0.3, color: COLOR }) — for graph nodes
- new Dot({ point: [x,y,0], color: COLOR })
- new Line({ start: [x1,y1,0], end: [x2,y2,0], color: COLOR }) — for edges
- new Arrow({ start: [x1,y1,0], end: [x2,y2,0], color: COLOR }) — directed edges
- new Text({ text: 'A', color: COLOR }) — node labels
- new VGroup(obj1, obj2, ...)

COLORS: RED, BLUE, GREEN, YELLOW, WHITE, PURPLE, ORANGE

ANIMATIONS: Create, FadeIn, FadeOut, Write, Indicate

EDGE DRAWING STRATEGY:
- Draw edges CENTER-TO-CENTER (from node center to node center)
- Edges render BELOW nodes visually (draw edges first, then nodes on top)
- This avoids the impossible task of calculating exact border intersections
- Pattern: draw all edges → then draw all node circles → then draw labels

NODE LAYOUT STRATEGY:
- For N ≤ 6 nodes: arrange in a circle with radius 2.5
  Formula: x = 2.5 * Math.cos(i * 2*Math.PI/N), y = 2.5 * Math.sin(i * 2*Math.PI/N)
- For trees: use level-based layout (root at top, children below)
  Level 0: y=3, Level 1: y=1, Level 2: y=-1
  Spread children evenly on x-axis

⚠️ BANNED:
- new Graph(...) ← does NOT exist. Build manually.
- new Tree(...) ← does NOT exist. Build manually.
- nodeA.getEdgeCenter() ← does NOT exist.
- Python syntax

EXAMPLE — Triangle graph (3 nodes in circle):
const R = 2.5;
const positions = [0, 1, 2].map(i => [R * Math.cos(i * 2*Math.PI/3 + Math.PI/2), R * Math.sin(i * 2*Math.PI/3 + Math.PI/2), 0]);

// Draw edges first (below nodes)
const e01 = new Line({ start: positions[0], end: positions[1], color: YELLOW });
const e12 = new Line({ start: positions[1], end: positions[2], color: YELLOW });
const e02 = new Line({ start: positions[0], end: positions[2], color: YELLOW });
await scene.play(new Create(e01), new Create(e12), new Create(e02));

// Draw nodes on top
const nodes = positions.map(p => { const c = new Circle({ radius: 0.35, color: BLUE }); c.shift(p); return c; });
await scene.play(new Create(nodes[0]), new Create(nodes[1]), new Create(nodes[2]));

// Labels
const labels = ['A', 'B', 'C'].map((name, i) => { const t = new Text({ text: name, color: WHITE }); t.shift(positions[i]); return t; });
await scene.play(new Write(labels[0]), new Write(labels[1]), new Write(labels[2]));
await scene.wait(2);
```

---

## 5. LINTER / JSON ASSEMBLER & VALIDATOR

**Input:** 
- `solver_text`: Raw plain text from Math Solver
- `manim_code`: Raw plain code from Manim Sub-Agent (or null if VIZ=NONE)
- `diagram_code`: Raw Mermaid code (or null if DIAGRAM=no)
- `title`: From Supervisor SUMMARY

**Output:** Valid JSON response for frontend

**THIS IS NOT AN LLM AGENT.** This is deterministic Python code that:

```python
import json

def assemble_response(title: str, solver_text: str, manim_code: str | None, diagram_code: str | None) -> dict:
    """
    Assemble the final JSON response from raw agent outputs.
    Handles all escaping and validation.
    """
    blocks = []
    
    # 1. Add solver text as TEXT block
    # json.dumps() handles all escaping automatically (\n, \\, etc.)
    if solver_text:
        blocks.append({"type": "TEXT", "content": solver_text.strip()})
    
    # 2. Add manim code as MANIM block (if present)
    if manim_code and manim_code.strip():
        blocks.append({"type": "MANIM", "content": manim_code.strip()})
    
    # 3. Add diagram as DIAGRAM block (if present)
    if diagram_code and diagram_code.strip():
        blocks.append({"type": "DIAGRAM", "content": diagram_code.strip()})
    
    # 4. Validate: ensure we have at least 1 block
    if not blocks:
        blocks.append({"type": "TEXT", "content": "Không có kết quả."})
    
    result = {"title": title or "Response", "blocks": blocks}
    
    # 5. Final validation: ensure it serializes to valid JSON
    json.dumps(result)  # Will raise if invalid
    
    return result
```

**WHY THIS IS CODE, NOT LLM:**
- Escaping LaTeX backslashes (\frac, \Rightarrow) is a mechanical task
- `json.dumps()` in Python handles ALL escaping correctly and deterministically
- No LLM can reliably produce valid JSON with embedded LaTeX + code
- This eliminates the #1 source of JSONDecodeError

**FLOW:**
1. Math Solver outputs raw text with \( \) LaTeX → stored as Python string
2. Manim Agent outputs raw JS code → stored as Python string  
3. `json.dumps({"content": raw_text})` automatically escapes \n → \\n, \ → \\, etc.
4. Frontend receives valid JSON, parses it, renders LaTeX with KaTeX/MathJax

---

## Summary of Fixes Applied

| Issue | Root Cause | Fix |
|-------|-----------|-----|
| JSONDecodeError from LaTeX | LLM tries to produce JSON with raw \frac | Linter is CODE (json.dumps), not LLM |
| `new Sphere()` crash | Contradictory docs in 3D prompt | Removed Sphere from pre-imported list, only SurfacePresets.sphere() |
| Edge coordinates wrong in Discrete | AI can't calculate border offsets | Draw edges center-to-center, render edges BEFORE nodes |
| JSON validation gap | No single owner of final JSON | Linter/Assembler is deterministic code, validates before return |
| Math Solver breaks JSON | LaTeX \\ in JSON strings | Math Solver outputs PLAIN TEXT, never JSON |
