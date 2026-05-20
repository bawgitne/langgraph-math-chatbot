import type { LessonResponse, PipelineSSEEvent } from '../types';

const API_BASE_URL = 'http://localhost:8000';

/**
 * Send a message to the chat API and return the structured lesson response.
 * Handles network errors, rate limiting (429), service unavailable (503),
 * and server errors (500) with user-friendly messages.
 */
export async function sendMessage(message: string): Promise<LessonResponse> {
  let response: Response;

  try {
    response = await fetch(`${API_BASE_URL}/api/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ message }),
    });
  } catch {
    throw new Error(
      'Unable to connect to the server. Please check your connection and try again.'
    );
  }

  if (!response.ok) {
    if (response.status === 429) {
      throw new Error(
        'You are sending messages too quickly. Please wait a moment and try again.'
      );
    }
    if (response.status === 503) {
      throw new Error(
        'All AI providers are temporarily unavailable. Please try again in a minute.'
      );
    }
    if (response.status === 500) {
      throw new Error(
        'An unexpected server error occurred. Please try again later.'
      );
    }
    // Generic error for other status codes
    throw new Error(
      `Request failed (${response.status}). Please try again.`
    );
  }

  const data: LessonResponse = await response.json();
  return data;
}

/**
 * Stream a message to the chat API via SSE, receiving lesson events in realtime.
 * Returns an AbortController to allow cancellation.
 */
export function streamMessage(
  message: string,
  onEvent: (event: PipelineSSEEvent) => void,
  onError: (error: string) => void
): AbortController {
  const controller = new AbortController();

  fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
    signal: controller.signal,
  })
    .then((response) => {
      if (!response.ok) {
        if (response.status === 429) {
          throw new Error(
            'You are sending messages too quickly. Please wait a moment and try again.'
          );
        }
        if (response.status === 503) {
          throw new Error(
            'All AI providers are temporarily unavailable. Please try again in a minute.'
          );
        }
        throw new Error(`Request failed (${response.status}). Please try again.`);
      }

      const reader = response.body!.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      function read(): void {
        reader.read().then(({ done, value }) => {
          if (done) return;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n\n');
          buffer = lines.pop() || '';

          for (const line of lines) {
            if (line.startsWith('data: ')) {
              try {
                const data: PipelineSSEEvent = JSON.parse(line.slice(6));
                onEvent(data);
              } catch {
                // Skip malformed JSON
              }
            }
          }
          read();
        }).catch((err) => {
          if (err.name !== 'AbortError') {
            onError(err.message || 'Stream read error');
          }
        });
      }

      read();
    })
    .catch((err) => {
      if (err.name !== 'AbortError') {
        onError(err.message || 'Connection failed');
      }
    });

  return controller;
}
