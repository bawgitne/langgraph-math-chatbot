import type { PipelineNode } from '../types';
import './PipelinePanel.css';

interface PipelinePanelProps {
  nodes: PipelineNode[];
  visible: boolean;
}

/**
 * Pipeline visualization panel showing LangGraph execution nodes
 * with real-time status updates via SSE.
 */
export function PipelinePanel({ nodes, visible }: PipelinePanelProps) {
  if (!visible) return null;

  return (
    <aside className="pipeline-panel" aria-label="Pipeline execution status">
      <h3 className="pipeline-panel__title">Execution Trace</h3>
      <div className="pipeline-panel__nodes">
        {nodes.map((node, index) => (
          <div key={node.id} className="pipeline-panel__node-wrapper">
            <div className={`pipeline-node pipeline-node--${node.status}`}>
              <div className="pipeline-node__label">{node.label}</div>
              {node.model && (
                <div className="pipeline-node__model">🤖 {node.model}</div>
              )}
              {node.detail && (
                <div className="pipeline-node__detail">{node.detail}</div>
              )}
            </div>
            {index < nodes.length - 1 && (
              <div className="pipeline-arrow" aria-hidden="true">
                <svg width="16" height="24" viewBox="0 0 16 24">
                  <line x1="8" y1="0" x2="8" y2="18" stroke="currentColor" strokeWidth="2" />
                  <polygon points="3,16 8,23 13,16" fill="currentColor" />
                </svg>
              </div>
            )}
          </div>
        ))}
      </div>
    </aside>
  );
}
