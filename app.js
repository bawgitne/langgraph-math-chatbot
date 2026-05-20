const sample = `flowchart LR
    Guitar[Electric_Guitar] -->|consists_of|> Body[Body]
    Guitar -->|consists_of|> Neck[Neck]
    Guitar -->|consists_of|> Strings[Strings]
    Body -->|has|> Bridge[Bridge]
    Neck -->|has|> Fretboard[Fretboard]
    Fretboard -->|has|> Frets[Frets]
    Strings -->|attach_to|> Bridge
    Strings -->|attach_to|> Tuners[Tuners]
    Guitar -->|played_with|> Pick[Pick]
    Guitar -->|played_with|> Fingers[Fingers]
    subgraph types
        Acoustic_Guitar[Acoustic_Guitar]
        Electric_Guitar -->|type_of|> Acoustic_Guitar
        Bass_Guitar[Bass_Guitar]
        Electric_Guitar -->|type_of|> Bass_Guitar
    end
    subgraph parts
        Bridge
        Tuners
        Fretboard
        Frets
    end
    subgraph techniques
        Strumming[Strumming]
        Picking[Picking]
        Sliding[Sliding]
        Guitar -->|uses|> Strumming
        Guitar -->|uses|> Picking
        Guitar -->|uses|> Sliding
    end`;

const THEME = {
  bg: "#0b0713",
  surface: "#160f29",
  surfaceStrong: "#21133a",
  brand: "#7b2cbf",
  neon: "#9d4edd",
  glow: "#e0aaff",
  text: "#f5f1ff"
};

const codeInput = document.querySelector("#codeInput");
const diagram = document.querySelector("#diagram");
const status = document.querySelector("#status");
const diagramWrap = document.querySelector("#diagramWrap");
const stage = document.querySelector("#stage");
const directionSelect = document.querySelector("#directionSelect");
const layoutSelect = document.querySelector("#layoutSelect");

let zoom = 1;
let lastSvg = "";
let activeRenderer = "dagre";

function initializeMermaid(renderer = "dagre") {
  activeRenderer = renderer;
  mermaid.initialize({
    startOnLoad: false,
    securityLevel: "loose",
    theme: "base",
    flowchart: {
      defaultRenderer: renderer,
      htmlLabels: true,
      curve: renderer === "elk" ? "basis" : "cardinal",
      padding: 48,
      nodeSpacing: renderer === "elk" ? 120 : 96,
      rankSpacing: renderer === "elk" ? 150 : 118,
      wrappingWidth: 220
    },
    elk: {
      mergeEdges: false,
      nodePlacementStrategy: "BRANDES_KOEPF"
    },
    themeVariables: {
      background: THEME.bg,
      primaryColor: THEME.brand,
      primaryTextColor: THEME.text,
      primaryBorderColor: THEME.glow,
      secondaryColor: THEME.neon,
      tertiaryColor: THEME.surface,
      lineColor: THEME.glow,
      fontFamily: "Inter, Segoe UI, sans-serif",
      fontSize: "16px",
      edgeLabelBackground: THEME.bg,
      clusterBkg: THEME.surface,
      clusterBorder: THEME.glow
    }
  });
}

initializeMermaid();

function normalizeMermaid(source, direction = "LR") {
  const cleaned = source
    .replace(/\|>\s+/g, "| ")
    .replace(/\|>\s*$/gm, "|")
    .replace(/^(graph|flowchart)\s+(TB|TD|BT|RL|LR)\b/im, `flowchart ${direction}`)
    .trim();

  const withHeader = /^(graph|flowchart)\s+/im.test(cleaned)
    ? cleaned
    : `flowchart ${direction}\n${cleaned}`;

  return liftExternalSubgraphEdges(withHeader);
}

function liftExternalSubgraphEdges(source) {
  const lines = source.split(/\r?\n/);
  const output = [];
  const lifted = [];

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    const trimmed = line.trim();

    if (!/^subgraph\b/i.test(trimmed)) {
      output.push(line);
      continue;
    }

    const block = [line];
    index += 1;
    while (index < lines.length && lines[index].trim().toLowerCase() !== "end") {
      block.push(lines[index]);
      index += 1;
    }

    const endLine = index < lines.length ? lines[index] : "    end";
    const localNodes = new Set();
    const body = block.slice(1);

    body.forEach((bodyLine) => {
      const bodyTrimmed = bodyLine.trim();
      if (!bodyTrimmed || hasArrow(bodyTrimmed)) return;
      const id = readNodeId(bodyTrimmed);
      if (id) localNodes.add(id);
    });

    output.push(block[0]);
    body.forEach((bodyLine) => {
      const bodyTrimmed = bodyLine.trim();
      const edge = readEdge(bodyTrimmed);
      const touchesOutside = edge && (!localNodes.has(edge.from) || !localNodes.has(edge.to));

      if (touchesOutside) {
        lifted.push(bodyLine);
      } else {
        output.push(bodyLine);
      }
    });
    output.push(endLine);
  }

  if (lifted.length) {
    output.push(...lifted);
  }

  return output.join("\n");
}

function hasArrow(line) {
  return /(?:-->|---|==>|-\.->|--|==)(?:\|[^|]*\|)?/.test(line);
}

function readNodeId(fragment) {
  const match = fragment.trim().match(/^([A-Za-z_][\w-]*)/);
  return match ? match[1] : "";
}

function readEdge(line) {
  const match = line.match(/^(.+?)\s*(?:-->|---|==>|-\.->|--|==)(?:\|[^|]*\|)?\s*(.+)$/);
  if (!match) return null;

  return {
    from: readNodeId(match[1]),
    to: readNodeId(match[2])
  };
}

function styleRenderedSvg(svg) {
  svg.style.background = THEME.bg;

  svg.querySelectorAll("rect, polygon, circle, ellipse").forEach((shape) => {
    shape.style.stroke = THEME.glow;
    shape.style.strokeWidth = "1px";
    shape.style.fill = THEME.brand;
  });

  svg.querySelectorAll(".node rect, .node polygon, .node circle, .node ellipse").forEach((shape) => {
    const tag = shape.tagName.toLowerCase();
    shape.style.stroke = THEME.glow;
    shape.style.strokeWidth = "1px";

    if (tag === "polygon") {
      shape.style.fill = THEME.neon;
    } else {
      shape.style.fill = THEME.brand;
    }
    shape.style.filter = "drop-shadow(0 0 18px rgba(224, 170, 255, 0.22)) drop-shadow(0 12px 28px rgba(0, 0, 0, 0.34))";
  });

  svg.querySelectorAll(".node").forEach((node) => {
    const id = node.id.toLowerCase();
    const label = node.textContent.toLowerCase();
    const shape = node.querySelector("rect, polygon, circle, ellipse");
    if (!shape) return;

    if (id.includes("guitar") || label.includes("guitar")) {
      shape.style.fill = THEME.neon;
    }

    if (shape.tagName.toLowerCase() === "rect" && (label.includes("guitar") || label.includes("pick") || label.includes("fingers"))) {
      shape.setAttribute("rx", "18");
      shape.setAttribute("ry", "18");
    }
  });

  svg.querySelectorAll(".edgePath path").forEach((path) => {
    path.style.stroke = THEME.glow;
    path.style.strokeWidth = activeRenderer === "dagre" ? "1.8px" : "2.2px";
    path.style.strokeDasharray = "0";
    path.style.strokeLinecap = "round";
    path.style.strokeLinejoin = "round";
    path.style.fill = "none";
  });

  svg.querySelectorAll(".arrowMarkerPath, marker path").forEach((marker) => {
    marker.style.fill = THEME.glow;
    marker.style.stroke = THEME.glow;
  });

  svg.querySelectorAll(".edgeLabel, .label, .nodeLabel, .cluster-label, .edgeLabel span, .label span, text").forEach((label) => {
    label.style.color = THEME.text;
    label.style.fill = THEME.text;
  });

  svg.querySelectorAll(".edgeLabel rect, .labelBkg").forEach((labelBg) => {
    labelBg.style.fill = THEME.bg;
    labelBg.style.opacity = "0.92";
    labelBg.style.stroke = "transparent";
  });

  svg.querySelectorAll(".cluster rect, g.cluster rect").forEach((cluster) => {
    cluster.style.fill = THEME.surface;
    cluster.style.stroke = "rgba(224, 170, 255, 0.45)";
    cluster.style.strokeWidth = "1.5px";
    cluster.setAttribute("rx", "10");
    cluster.setAttribute("ry", "10");
  });
}

async function renderDiagram() {
  const preferredRenderer = layoutSelect.value;
  if (activeRenderer !== preferredRenderer) {
    initializeMermaid(preferredRenderer);
  }

  const source = normalizeMermaid(codeInput.value, directionSelect.value);
  if (!source) {
    diagram.innerHTML = "";
    setStatus("Chua co code de render.");
    return;
  }

  try {
    setStatus("Dang render...");
    await drawMermaid(source);
    setStatus(`Da render bang ${activeRenderer.toUpperCase()} layout, huong ${directionSelect.value}.`);
  } catch (error) {
    if (activeRenderer === "elk") {
      initializeMermaid("dagre");
      try {
        await drawMermaid(source);
        setStatus(`ELK khong kha dung, da fallback sang DAGRE layout huong ${directionSelect.value}.`);
        return;
      } catch (fallbackError) {
        diagram.innerHTML = "";
        setStatus(fallbackError.message || "Khong render duoc diagram.", true);
        return;
      }
    }

    diagram.innerHTML = "";
    setStatus(error.message || "Khong render duoc diagram.", true);
  }
}

async function drawMermaid(source) {
  const id = `diagram-${activeRenderer}-${Date.now()}`;
  const { svg } = await mermaid.render(id, source);
  diagram.innerHTML = svg;
  const svgNode = diagram.querySelector("svg");
  if (!svgNode) return;

  svgNode.removeAttribute("height");
  svgNode.setAttribute("role", "img");
  svgNode.setAttribute("aria-label", "Generated flowchart diagram");
  styleRenderedSvg(svgNode);
  cropSvgToContent(svgNode);
  fitDiagram(svgNode);
  lastSvg = new XMLSerializer().serializeToString(svgNode);
}

function cropSvgToContent(svgNode) {
  const graph = svgNode.querySelector("g");
  if (!graph || typeof graph.getBBox !== "function") return;

  const box = graph.getBBox();
  const padding = 48;
  const x = Math.floor(box.x - padding);
  const y = Math.floor(box.y - padding);
  const width = Math.ceil(box.width + padding * 2);
  const height = Math.ceil(box.height + padding * 2);

  svgNode.setAttribute("viewBox", `${x} ${y} ${width} ${height}`);
  svgNode.removeAttribute("width");
  svgNode.removeAttribute("height");
}

function fitDiagram(svgNode) {
  const stageWidth = stage.clientWidth || 900;
  const maxWidth = activeRenderer === "dagre"
    ? Math.max(stageWidth * 1.45, 980)
    : Math.max(stageWidth - 96, 320);
  const targetWidth = maxWidth;

  svgNode.style.width = `${Math.round(targetWidth)}px`;
  svgNode.style.height = "auto";
  setZoom(1);
}

function setStatus(message, isError = false) {
  status.textContent = message;
  status.classList.toggle("error", isError);
}

function setZoom(nextZoom) {
  zoom = Math.min(1.8, Math.max(0.45, nextZoom));
  diagramWrap.style.transform = `scale(${zoom})`;
  document.querySelector("#zoomReset").textContent = `${Math.round(zoom * 100)}`;
}

async function copySvg() {
  if (!lastSvg) await renderDiagram();
  await navigator.clipboard.writeText(lastSvg);
  setStatus("Da copy SVG vao clipboard.");
}

function download(filename, blob) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function downloadSvg() {
  if (!lastSvg) return setStatus("Hay render diagram truoc.");
  download("diagram.svg", new Blob([lastSvg], { type: "image/svg+xml" }));
  setStatus("Da tao file SVG.");
}

function downloadPng() {
  if (!lastSvg) return setStatus("Hay render diagram truoc.");

  const svgBlob = new Blob([lastSvg], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(svgBlob);
  const img = new Image();

  img.onload = () => {
    const canvas = document.createElement("canvas");
    const scale = 2;
    canvas.width = img.width * scale;
    canvas.height = img.height * scale;
    const context = canvas.getContext("2d");
    context.fillStyle = THEME.bg;
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (blob) download("diagram.png", blob);
      URL.revokeObjectURL(url);
      setStatus("Da tao file PNG.");
    }, "image/png");
  };

  img.onerror = () => {
    URL.revokeObjectURL(url);
    setStatus("Khong tao duoc PNG tu SVG nay.", true);
  };

  img.src = url;
}

document.querySelector("#renderBtn").addEventListener("click", renderDiagram);
directionSelect.addEventListener("change", renderDiagram);
layoutSelect.addEventListener("change", renderDiagram);
document.querySelector("#loadSample").addEventListener("click", () => {
  codeInput.value = sample;
  renderDiagram();
});
document.querySelector("#copySvgBtn").addEventListener("click", copySvg);
document.querySelector("#downloadSvgBtn").addEventListener("click", downloadSvg);
document.querySelector("#downloadPngBtn").addEventListener("click", downloadPng);
document.querySelector("#zoomIn").addEventListener("click", () => setZoom(zoom + 0.1));
document.querySelector("#zoomOut").addEventListener("click", () => setZoom(zoom - 0.1));
document.querySelector("#zoomReset").addEventListener("click", () => {
  setZoom(1);
  stage.scrollTo({ top: 0, left: 0, behavior: "smooth" });
});

codeInput.value = sample;
renderDiagram();
