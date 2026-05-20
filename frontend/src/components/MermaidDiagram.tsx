import { useEffect, useRef, useState } from 'react';
import mermaid from 'mermaid';

const THEME = {
  bg: '#0b0713',
  surface: '#160f29',
  brand: '#7b2cbf',
  neon: '#9d4edd',
  glow: '#e0aaff',
  text: '#f5f1ff',
};

// Initialize mermaid with dark neon theme (from app.js)
mermaid.initialize({
  startOnLoad: false,
  securityLevel: 'loose',
  theme: 'base',
  flowchart: {
    defaultRenderer: 'dagre-wrapper' as const,
    htmlLabels: true,
    curve: 'cardinal',
    padding: 48,
    nodeSpacing: 96,
    rankSpacing: 118,
    wrappingWidth: 220,
  },
  themeVariables: {
    background: THEME.bg,
    primaryColor: THEME.brand,
    primaryTextColor: THEME.text,
    primaryBorderColor: THEME.glow,
    secondaryColor: THEME.neon,
    tertiaryColor: THEME.surface,
    lineColor: THEME.glow,
    fontFamily: 'Inter, Segoe UI, sans-serif',
    fontSize: '16px',
    edgeLabelBackground: THEME.bg,
    clusterBkg: THEME.surface,
    clusterBorder: THEME.glow,
  },
});

interface MermaidDiagramProps {
  code: string;
}

/**
 * Normalize Mermaid source code to fix common LLM syntax errors.
 * Ported from app.js normalizeMermaid + liftExternalSubgraphEdges.
 */
function normalizeMermaid(source: string): string {
  let cleaned = source
    // Fix |> pattern (LLM generates -->|text|> instead of -->|text|)
    .replace(/\|>\s+/g, '| ')
    .replace(/\|>\s*$/gm, '|')
    .replace(/\|>(\w)/g, '| $1')
    // Fix invalid directions: LT→LR, RT→RL, DT→TD, etc.
    .replace(/^(flowchart|graph)\s+(LT|lt)\b/im, '$1 LR')
    .replace(/^(flowchart|graph)\s+(RT|rt)\b/im, '$1 RL')
    .replace(/^(flowchart|graph)\s+(DT|dt|DL|dl|DR|dr)\b/im, '$1 TD')
    .trim();

  if (!/^(graph|flowchart)\s+(TD|TB|BT|LR|RL)\s*/im.test(cleaned)) {
    // If header exists but direction is invalid, fix it
    cleaned = cleaned.replace(/^(flowchart|graph)\s+\S+/im, '$1 TD');
  }

  if (!/^(graph|flowchart)\s+/im.test(cleaned)) {
    cleaned = `flowchart TD\n${cleaned}`;
  }

  return liftExternalSubgraphEdges(cleaned);
}

/**
 * Move edges that reference nodes outside their subgraph to the top level.
 * This fixes "Setting X as parent of X would create a cycle" errors.
 * Ported from app.js.
 */
function liftExternalSubgraphEdges(source: string): string {
  const lines = source.split(/\r?\n/);
  const output: string[] = [];
  const lifted: string[] = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!/^subgraph\b/i.test(trimmed)) {
      output.push(line);
      continue;
    }

    // Found a subgraph — collect its body
    const block: string[] = [line];
    i++;
    while (i < lines.length && lines[i].trim().toLowerCase() !== 'end') {
      block.push(lines[i]);
      i++;
    }
    const endLine = i < lines.length ? lines[i] : '    end';

    // Identify local nodes (non-edge lines)
    const localNodes = new Set<string>();
    const body = block.slice(1);
    body.forEach((bodyLine) => {
      const bt = bodyLine.trim();
      if (!bt || hasArrow(bt)) return;
      const id = readNodeId(bt);
      if (id) localNodes.add(id);
    });

    // Output subgraph header
    output.push(block[0]);

    // Check each body line — lift edges that touch outside nodes
    body.forEach((bodyLine) => {
      const bt = bodyLine.trim();
      const edge = readEdge(bt);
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

  return output.join('\n');
}

function hasArrow(line: string): boolean {
  return /(?:-->|---|==>|-\.->|--|==)(?:\|[^|]*\|)?/.test(line);
}

function readNodeId(fragment: string): string {
  const match = fragment.trim().match(/^([A-Za-z_][\w-]*)/);
  return match ? match[1] : '';
}

function readEdge(line: string): { from: string; to: string } | null {
  const match = line.match(/^(.+?)\s*(?:-->|---|==>|-\.->|--|==)(?:\|[^|]*\|)?\s*(.+)$/);
  if (!match) return null;
  return {
    from: readNodeId(match[1]),
    to: readNodeId(match[2]),
  };
}

/**
 * Apply custom neon styling to rendered SVG (from app.js styleRenderedSvg).
 */
function styleRenderedSvg(svg: SVGElement): void {
  svg.style.background = THEME.bg;

  svg.querySelectorAll<SVGElement>('.node rect, .node polygon, .node circle, .node ellipse').forEach((shape) => {
    shape.style.stroke = THEME.glow;
    shape.style.strokeWidth = '1px';
    shape.style.fill = THEME.brand;
    shape.style.filter = 'drop-shadow(0 0 18px rgba(224, 170, 255, 0.22)) drop-shadow(0 12px 28px rgba(0, 0, 0, 0.34))';
  });

  svg.querySelectorAll<SVGElement>('.edgePath path').forEach((path) => {
    path.style.stroke = THEME.glow;
    path.style.strokeWidth = '1.8px';
    path.style.strokeDasharray = '0';
    path.style.strokeLinecap = 'round';
    path.style.fill = 'none';
  });

  svg.querySelectorAll<SVGElement>('.arrowMarkerPath, marker path').forEach((marker) => {
    marker.style.fill = THEME.glow;
    marker.style.stroke = THEME.glow;
  });

  svg.querySelectorAll<SVGElement>('.edgeLabel, .label, .nodeLabel, .cluster-label, text').forEach((label) => {
    label.style.color = THEME.text;
    label.style.fill = THEME.text;
  });

  svg.querySelectorAll<SVGElement>('.edgeLabel rect, .labelBkg').forEach((labelBg) => {
    labelBg.style.fill = THEME.bg;
    labelBg.style.opacity = '0.92';
    labelBg.style.stroke = 'transparent';
  });

  svg.querySelectorAll<SVGElement>('.cluster rect, g.cluster rect').forEach((cluster) => {
    cluster.style.fill = THEME.surface;
    cluster.style.stroke = 'rgba(224, 170, 255, 0.45)';
    cluster.style.strokeWidth = '1.5px';
    cluster.setAttribute('rx', '10');
    cluster.setAttribute('ry', '10');
  });
}

/**
 * Renders a Mermaid.js diagram from code string with neon dark theme.
 * Normalizes code to fix LLM syntax errors before rendering.
 * Falls back to showing raw code with an error message on render failure.
 */
export function MermaidDiagram({ code }: MermaidDiagramProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!code || !containerRef.current) return;

    const renderDiagram = async () => {
      const id = `mermaid-${Date.now()}`;
      const normalized = normalizeMermaid(code);

      try {
        const { svg } = await mermaid.render(id, normalized);
        if (containerRef.current) {
          containerRef.current.innerHTML = svg;
          const svgEl = containerRef.current.querySelector('svg');
          if (svgEl) {
            svgEl.removeAttribute('height');
            svgEl.style.width = '100%';
            svgEl.style.height = 'auto';
            svgEl.style.borderRadius = '8px';
            styleRenderedSvg(svgEl);
          }
          setError(null);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to render diagram');
        if (containerRef.current) {
          containerRef.current.innerHTML = '';
        }
      }
    };

    renderDiagram();
  }, [code]);

  return (
    <div className="mermaid-diagram">
      {error && (
        <div className="mermaid-diagram__error" role="alert">
          <p>Diagram render error: {error}</p>
          <pre className="mermaid-diagram__raw-code">{code}</pre>
        </div>
      )}
      <div ref={containerRef} className="mermaid-diagram__container" />
    </div>
  );
}

export default MermaidDiagram;
