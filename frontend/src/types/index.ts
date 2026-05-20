/**
 * TypeScript interfaces for the AI Chatbot frontend.
 */

/** A single block in a structured lesson response. */
export interface LessonBlock {
  type: 'TEXT' | 'MANIM' | 'DIAGRAM';
  content: string;
}

/** Structured lesson response from the backend. */
export interface LessonResponse {
  title: string;
  blocks: LessonBlock[];
}

/** Represents a single chat message in the conversation. */
export interface ChatMessage {
  id: string;
  role: 'user' | 'bot';
  content: string;
  blocks?: LessonBlock[];
  title?: string;
  timestamp: Date;
  isError?: boolean;
  /** @deprecated Legacy fields kept for backward compatibility */
  intent?: string;
  confidence?: number;
  diagramCode?: string;
  manimCode?: string;
  videoUrl?: string;
}

/** Application-level chat state. */
export interface ChatState {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
}

/** Legacy response shape from the backend POST /api/chat endpoint. */
export interface ChatResponse {
  response: string;
  intent: string;
  confidence: number;
  diagram_code: string | null;
  manim_code: string | null;
  video_url: string | null;
}

/** Pipeline node status for visualization */
export type NodeStatus = 'pending' | 'running' | 'success' | 'error';

/** A single node in the pipeline visualization */
export interface PipelineNode {
  id: string;
  label: string;
  status: NodeStatus;
  model?: string;
  detail?: string;
}

/** SSE event from the backend (new lesson-based format) */
export interface PipelineSSEEvent {
  type: 'node_update' | 'result' | 'done';
  node?: string;
  status?: NodeStatus;
  model?: string | null;
  detail?: string | null;
  // New lesson result fields
  title?: string;
  blocks?: LessonBlock[];
  // Legacy result fields
  response?: string;
  intent?: string;
  confidence?: number;
  diagram_code?: string | null;
  manim_code?: string | null;
  video_url?: string | null;
}
