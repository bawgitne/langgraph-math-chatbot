import { useState } from 'react';
import type { ChatMessage, ChatState, PipelineNode, PipelineSSEEvent } from '../types';
import { streamMessage } from '../services/api';
import { ChatInput } from './ChatInput';
import { LoadingIndicator } from './LoadingIndicator';
import { MessageList } from './MessageList';
import { PipelinePanel } from './PipelinePanel';

function extractJsonText(text: string): string {
  const stripped = text.trim().replace(/^```(?:json)?\s*\n([\s\S]*?)\n```$/i, '$1').trim();
  const start = stripped.indexOf('{');
  const end = stripped.lastIndexOf('}');
  return start >= 0 && end > start ? stripped.slice(start, end + 1) : stripped;
}

function repairRawContentStrings(text: string): string {
  return text.replace(/\\'/g, "'")
    .replace(/("content"\s*:\s*)`([\s\S]*?)`/g, (_match, prefix, content) => {
      return `${prefix}${JSON.stringify(content)}`;
    })
    .replace(/("content"\s*:\s*)"""([\s\S]*?)"""/g, (_match, prefix, content) => {
      return `${prefix}${JSON.stringify(content)}`;
    })
    .replace(/("content"\s*:\s*)'''([\s\S]*?)'''/g, (_match, prefix, content) => {
      return `${prefix}${JSON.stringify(content)}`;
    });
}

function parseLessonLikeText(text: string): any | null {
  const jsonText = extractJsonText(text);
  try {
    return JSON.parse(jsonText);
  } catch {
    try {
      return JSON.parse(repairRawContentStrings(jsonText));
    } catch {
      return null;
    }
  }
}

function normalizeLesson(rawLesson: any): any {
  if (typeof rawLesson === 'string') {
    return parseLessonLikeText(rawLesson) || {
      title: 'Response',
      blocks: [{ type: 'TEXT', content: rawLesson }],
    };
  }

  const blocks = Array.isArray(rawLesson?.blocks) ? rawLesson.blocks : [];
  const onlyFallbackText =
    blocks.length === 1 &&
    blocks[0]?.type === 'TEXT' &&
    typeof blocks[0]?.content === 'string' &&
    blocks[0].content.trim().includes('"blocks"');

  if (onlyFallbackText) {
    return parseLessonLikeText(blocks[0].content) || rawLesson;
  }

  return rawLesson;
}

const initialPipelineNodes: PipelineNode[] = [
  { id: 'supervisor', label: 'Supervisor', status: 'pending' },
  { id: 'math_solver', label: 'Math Solver', status: 'pending' },
  { id: 'manim_agent', label: 'Manim Agent', status: 'pending' },
  { id: 'manim_3d', label: '↳ 3D Scene', status: 'pending' },
  { id: 'manim_2d', label: '↳ 2D Graph', status: 'pending' },
  { id: 'manim_linalg', label: '↳ Linear Algebra', status: 'pending' },
  { id: 'manim_discrete', label: '↳ Discrete Math', status: 'pending' },
  { id: 'linter', label: 'Linter / Assembler', status: 'pending' },
  { id: 'response', label: 'Response → User', status: 'pending' },
];

function updatePipelineNode(
  nodes: PipelineNode[],
  event: PipelineSSEEvent
): PipelineNode[] {
  if (!event.node || !event.status) return nodes;

  return nodes.map((node) =>
    node.id === event.node
      ? {
          ...node,
          status: event.status!,
          model: event.model || undefined,
          detail: event.detail || undefined,
        }
      : node
  );
}

/**
 * Root chat component managing conversation state and message flow.
 * Uses the new lesson-based architecture: single LLM call returns structured blocks.
 */
export function ChatApp() {
  const [state, setState] = useState<ChatState>({
    messages: [],
    isLoading: false,
    error: null,
  });
  const [pipelineNodes, setPipelineNodes] = useState<PipelineNode[]>(initialPipelineNodes);

  const handleSendMessage = async (text: string) => {
    if (!text.trim() || state.isLoading) return;

    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: text.trim(),
      timestamp: new Date(),
    };

    setState((prev) => ({
      ...prev,
      messages: [...prev.messages, userMessage],
      isLoading: true,
      error: null,
    }));
    setPipelineNodes(initialPipelineNodes);

    streamMessage(
      text.trim(),
      (event) => {
        if (event.type === 'node_update') {
          setPipelineNodes((prev) => updatePipelineNode(prev, event));
          return;
        }

        if (event.type === 'result') {
          const lesson = normalizeLesson({
            title: event.title || 'Response',
            blocks: event.blocks || [],
          });

          const blocks = Array.isArray(lesson.blocks) ? lesson.blocks : [];
          const title = lesson.title || 'Response';
          const firstTextBlock = blocks.find((b: any) => b.type === 'TEXT');
          const summaryContent = firstTextBlock?.content || title;

          const botMessage: ChatMessage = {
            id: crypto.randomUUID(),
            role: 'bot',
            content: summaryContent,
            blocks: blocks,
            title: title,
            timestamp: new Date(),
          };

          setState((prev) => ({
            ...prev,
            messages: [...prev.messages, botMessage],
            error: null,
          }));
          return;
        }

        if (event.type === 'done') {
          setState((prev) => ({
            ...prev,
            isLoading: false,
          }));
        }
      },
      (errorMsg) => {
        setPipelineNodes((prev) =>
          prev.map((node) =>
            node.status === 'running' ? { ...node, status: 'error', detail: errorMsg } : node
          )
        );

        const errorMessage: ChatMessage = {
          id: crypto.randomUUID(),
          role: 'bot',
          content: errorMsg,
          timestamp: new Date(),
          isError: true,
        };

        setState((prev) => ({
          ...prev,
          messages: [...prev.messages, errorMessage],
          isLoading: false,
          error: errorMsg,
        }));
      }
    );
  };

  return (
    <div className="chat-app">
      <div className="chat-main">
        <MessageList messages={state.messages} />
        {state.isLoading && <LoadingIndicator />}
        <ChatInput onSend={handleSendMessage} disabled={state.isLoading} />
      </div>
      <PipelinePanel
        nodes={pipelineNodes}
        visible={state.isLoading || pipelineNodes.some((node) => node.status !== 'pending')}
      />
    </div>
  );
}

export default ChatApp;
