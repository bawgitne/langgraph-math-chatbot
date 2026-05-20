# Requirements Document

## Introduction

This document defines the functional and non-functional requirements for the LangGraph AI Chatbot system, derived from the technical design. The system is a text-only AI chatbot built on LangGraph's state machine orchestration with confidence-based routing, proactive suggestions, async tool execution with streaming, and full audit logging for explainability.

**Tech Stack**: Python (LangGraph + FastAPI) backend, React + TypeScript frontend, Redis for short-term state, Chroma/Qdrant for long-term vector memory, Free LLM API rotation (Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, Mistral).

## Glossary

- **LangGraph**: Python framework for building stateful, multi-actor applications with LLMs using graph-based state machines.
- **Confidence Score**: A float value between 0.0 and 1.0 indicating how certain a node is about its output.
- **SSE (Server-Sent Events)**: A protocol for streaming server-to-client updates over HTTP.
- **Intent**: A classified user action category (e.g., "draw_diagram", "analyze_data", "explain_concept").
- **Fan-out**: Executing multiple async tasks in parallel and aggregating their results.
- **Vector Store**: A database optimized for storing and querying high-dimensional embeddings (Chroma or Qdrant).
- **Node**: A processing unit in the LangGraph state machine that performs a specific function.

## Requirements

### Requirement 1: Intent Classification with Confidence Scoring

#### Acceptance Criteria

- 1.1 Given a user text message, the IntentClassifier node MUST return an intent from the supported intents list and a confidence score between 0.0 and 1.0.
- 1.2 Given a user message, the IntentClassifier MUST return the top-3 scored intents for transparency and routing decisions.
- 1.3 Given conversation context (last 5 messages), the IntentClassifier SHOULD use context to improve classification accuracy.

### Requirement 2: Confidence-Based Routing

#### Acceptance Criteria

- 2.1 Given an intent confidence score >= 0.7, the system MUST route the request to the DataValidator node.
- 2.2 Given an intent confidence score < 0.7, the system MUST route the request to the ClarificationAgent node.
- 2.3 Given clarification_count >= 3 regardless of confidence, the system MUST force-route to DataValidator with the best-guess intent.

### Requirement 3: Clarification Agent

#### Acceptance Criteria

- 3.1 Given an ambiguous intent (confidence < 0.7), the ClarificationAgent MUST generate a natural-language disambiguation question presenting the top intent candidates.
- 3.2 Given missing required data fields, the ClarificationAgent MUST ask specifically for the missing information.
- 3.3 The ClarificationAgent MUST increment the clarification_count by 1 on each invocation.
- 3.4 The clarification loop MUST terminate after a maximum of 3 attempts (clarification_count <= 3).

### Requirement 4: Data Validation

#### Acceptance Criteria

- 4.1 Given a classified intent, the DataValidator MUST check that all required parameters for that intent type are present.
- 4.2 Given all required fields are present and valid (validation_confidence >= 0.8), the system MUST route to the Executor node.
- 4.3 Given missing or invalid fields, the system MUST route to the ClarificationAgent with the list of missing fields.

### Requirement 5: Async Tool Execution

#### Acceptance Criteria

- 5.1 Given a validated intent, the Executor MUST look up the corresponding tools from the TOOL_REGISTRY and execute them.
- 5.2 When multiple tools are required, the Executor MUST execute them in parallel using async fan-out (asyncio.gather).
- 5.3 If one tool fails during parallel execution, the Executor MUST still collect results from successful tools and form an aggregate result.
- 5.4 The Executor MUST calculate an execution confidence score as the ratio of successful tools to total tools.

### Requirement 6: Streaming Partial Results

#### Acceptance Criteria

- 6.1 As each tool completes during execution, the system MUST emit an SSE "partial" event to the client with the tool's result.
- 6.2 The concatenation of all partial results MUST equal the final aggregate execution result.
- 6.3 The SSE stream MUST emit events in the order: "partial" (0 or more), "suggestion", "complete".

### Requirement 7: Proactive Suggestion Engine

#### Acceptance Criteria

- 7.1 After execution completes, the ProactiveSuggestion node MUST generate 2-3 contextual next-step suggestions.
- 7.2 Each suggestion MUST contain: text (natural language offer), intent_hint (valid intent from SUPPORTED_INTENTS), relevance_score (0-1), and category.
- 7.3 All suggestion intent_hints MUST be valid intents that exist in the system's intent registry.

### Requirement 8: Persona & Tone Adaptation

#### Acceptance Criteria

- 8.1 Given a user profile with technical_level "beginner", the system MUST produce step-by-step responses with simple language.
- 8.2 Given a user profile with technical_level "expert", the system MUST produce concise responses with technical terminology.
- 8.3 The PersonaToneAdapter MUST respect the user's preferred_language setting.
- 8.4 Applying the PersonaToneAdapter with the same profile and input MUST produce deterministically consistent output.

### Requirement 9: Audit Log & Explainability

#### Acceptance Criteria

- 9.1 For every completed request, the AuditLog node MUST record: all nodes visited, their confidence scores, timestamps, duration, and tools used.
- 9.2 The audit entry MUST include a human-readable reasoning_summary describing the decision chain.
- 9.3 The GET /api/audit/{request_id} endpoint MUST return the complete audit entry for the "Show reasoning" UI toggle.
- 9.4 Audit logs MUST NOT contain PII (personally identifiable information) — data must be sanitized before storage.

### Requirement 10: LLM Provider Management

#### Acceptance Criteria

- 10.1 The system MUST support multiple free LLM providers: Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, and Mistral.
- 10.2 The system MUST implement round-robin rotation across providers, selecting the next available provider based on priority and rate limit status.
- 10.3 When a provider returns a 429 (rate limit) error, the system MUST mark it as rate-limited with a 60-second cooldown and immediately try the next provider.
- 10.4 The system MUST track per-provider request counts (requests per minute and requests per day) and skip providers that have exceeded their limits.
- 10.5 If all providers are rate-limited or unavailable, the system MUST return a graceful error message indicating retry time.
- 10.6 The system MUST expose a provider status endpoint showing current usage and availability of each provider (without exposing API keys).

### Requirement 11: Session State Management (Redis)

#### Acceptance Criteria

- 11.1 The system MUST persist session state to Redis with a configurable TTL (default 1 hour).
- 11.2 Restoring a session from Redis MUST produce identical routing decisions as if the conversation never paused.
- 11.3 If Redis is unavailable, the system MUST fall back to in-memory state for the current request and queue writes for retry.

### Requirement 12: Long-Term Memory (Vector Store)

#### Acceptance Criteria

- 12.1 The system MUST store conversation memories in Chroma or Qdrant vector store with user_id metadata.
- 12.2 The system MUST retrieve relevant memories via semantic search when processing new messages.
- 12.3 If the vector store is unavailable, the system MUST continue functioning without long-term memory (degraded mode).

### Requirement 13: User Profile Adaptive Learning

#### Acceptance Criteria

- 13.1 The system MUST track user interaction patterns and update the user profile over time.
- 13.2 If a user requires more than 2 clarifications frequently, the system SHOULD lower their technical_level assessment.
- 13.3 User profiles MUST be stored in Redis and persist across sessions.

### Requirement 14: API Gateway & Security

#### Acceptance Criteria

- 14.1 The system MUST only accept text input — no file uploads or binary data.
- 14.2 The system MUST enforce per-user rate limiting (default 10 requests/minute).
- 14.3 All user input MUST be sanitized before inclusion in LLM prompts to prevent prompt injection.
- 14.4 The API MUST enforce strict CORS policy allowing only configured frontend origins.
- 14.5 LLM API keys MUST be stored in environment variables, never in code or logs.

### Requirement 15: Frontend Visualization

#### Acceptance Criteria

- 15.1 The frontend MUST display chat messages with streaming support (partial results shown as they arrive).
- 15.2 The frontend MUST display proactive suggestion chips that users can click to execute.
- 15.3 The frontend MUST provide a "Show reasoning" toggle that displays the audit trail with a flow diagram (Mermaid.js).
- 15.4 The frontend MUST show confidence indicators for the current response.
