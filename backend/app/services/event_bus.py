"""Event bus for streaming pipeline execution events via SSE."""

import asyncio
import json
from dataclasses import dataclass, field
from typing import AsyncGenerator
from enum import Enum


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    ERROR = "error"


@dataclass
class PipelineEvent:
    """A single pipeline execution event."""

    node: str  # "intent_classifier", "clarification_agent", "executor", "mermaid_renderer", "manim_renderer", "general_response"
    status: NodeStatus
    model: str | None = None  # Which LLM model is being used
    detail: str | None = None  # Extra info (intent, confidence, etc.)


class EventBus:
    """Per-request event bus that collects pipeline events for SSE streaming."""

    def __init__(self):
        self.events: list[PipelineEvent] = []
        self._queue: asyncio.Queue[PipelineEvent | None] = asyncio.Queue()

    def emit(
        self,
        node: str,
        status: NodeStatus,
        model: str | None = None,
        detail: str | None = None,
    ):
        """Emit a pipeline event."""
        event = PipelineEvent(node=node, status=status, model=model, detail=detail)
        self.events.append(event)
        self._queue.put_nowait(event)

    def complete(self):
        """Signal that the pipeline is done."""
        self._queue.put_nowait(None)

    async def stream(self) -> AsyncGenerator[str, None]:
        """Yield SSE-formatted events."""
        while True:
            event = await self._queue.get()
            if event is None:
                # Send final done event
                yield f"data: {json.dumps({'type': 'done'})}\n\n"
                break
            yield f"data: {json.dumps({'type': 'node_update', 'node': event.node, 'status': event.status.value, 'model': event.model, 'detail': event.detail})}\n\n"
