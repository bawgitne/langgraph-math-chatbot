# Implementation Plan: LangGraph AI Chatbot MVP Test

## Overview

This plan implements a stateless AI chatbot MVP using LangGraph with a FastAPI backend and React frontend. The pipeline processes user messages through IntentClassifier → ClarificationAgent OR Executor → Response, using free LLM API rotation across 6 providers. Implementation proceeds bottom-up: core models and utilities first, then LangGraph nodes, then API layer, then frontend.

## Tasks

- [x] 1. Set up project structure, dependencies, and core data models
  - [x] 1.1 Create Python backend project structure and install dependencies
    - Create directory structure: `backend/`, `backend/app/`, `backend/app/models/`, `backend/app/nodes/`, `backend/app/tools/`, `backend/app/services/`, `backend/tests/`
    - Create `backend/pyproject.toml` with dependencies: langgraph, langchain-openai, langchain-google-genai, langchain-mistralai, fastapi, uvicorn, pydantic, httpx, python-dotenv, pytest, pytest-asyncio, hypothesis
    - Create `backend/.env.example` with all 6 provider API key variable names (GROQ_API_KEY, CEREBRAS_API_KEY, GOOGLE_AI_KEY, OPENROUTER_API_KEY, GITHUB_TOKEN, MISTRAL_API_KEY)
    - _Requirements: 6.1, 7.2, 8.1_

  - [x] 1.2 Create core Pydantic models and TypedDict state
    - Implement `ChatState` TypedDict in `backend/app/models/state.py` with all fields: message, combined_message, current_intent, intent_confidence, top_intents, clarification_count, clarification_history, response, diagram_code, manim_code, error, route_decision, provider_used, duration_ms
    - Implement `ChatRequest`, `ChatResponse`, `ErrorResponse` Pydantic models in `backend/app/models/api.py`
    - Implement `IntentClassification`, `ScoredIntent` models in `backend/app/models/intent.py`
    - Implement `MermaidResult`, `ManimResult`, `ExecutionResult`, `ClarificationResult` models in `backend/app/models/results.py`
    - Implement `ProviderConfig` dataclass and `PROVIDER_CONFIGS` list in `backend/app/models/providers.py`
    - Add validation: intent_confidence in [0.0, 1.0], clarification_count in [0, 3], message max 2000 chars
    - _Requirements: 1.1, 1.2, 2.5, 8.3, 8.4_

  - [x] 1.3 Create React frontend project structure
    - Initialize React project with TypeScript in `frontend/` using Vite
    - Install dependencies: react, mermaid, react-syntax-highlighter, @types/react
    - Create directory structure: `frontend/src/components/`, `frontend/src/services/`, `frontend/src/types/`
    - Define TypeScript interfaces in `frontend/src/types/index.ts`: ChatMessage, ChatState, ChatResponse
    - _Requirements: 9.1_

- [x] 2. Implement LLM Provider Rotator service
  - [x] 2.1 Implement ProviderRotator class with round-robin selection
    - Create `backend/app/services/provider_rotator.py`
    - Implement `ProviderStatus` dataclass with fields: name, api_key_env, base_url, model, is_available, rate_limited_until, requests_this_minute, requests_today, minute_limit, daily_limit
    - Implement `LLMProviderRotator` class with `__init__` loading all 6 providers from PROVIDER_CONFIGS
    - Implement `get_next_available_provider()` — round-robin skipping rate-limited and over-limit providers
    - Implement `invoke(messages, **kwargs)` — call next available provider, handle HTTP 429 by marking rate-limited and retrying next
    - Implement `invoke_structured(messages, schema)` — structured output parsing for providers that support it, fallback JSON parsing for others
    - Implement `mark_rate_limited(provider)` — set rate_limited_until to current time + 60 seconds
    - Implement `get_health_status()` — return provider availability without exposing API keys
    - Implement `AllProvidersUnavailableError` with estimated_retry_seconds
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6_

  - [ ]* 2.2 Write property test for Provider round-robin with rate-limit skipping
    - **Property 6: Provider Round-Robin with Rate-Limit Skipping**
    - Test that for any sequence of calls, providers are selected in round-robin order and rate-limited providers are skipped
    - Use Hypothesis to generate random sequences of provider states (available/rate-limited) and verify selection order
    - **Validates: Requirements 6.2, 6.3, 6.4**

  - [ ]* 2.3 Write unit tests for ProviderRotator
    - Test round-robin cycles through all 6 providers in order
    - Test rate-limited provider is skipped and next is selected
    - Test 60-second cooldown expiry re-enables provider
    - Test AllProvidersUnavailableError raised when all providers exhausted
    - Test health status does not expose API keys
    - Test RPM/RPD limit tracking and enforcement
    - _Requirements: 6.2, 6.3, 6.4, 6.5, 6.6_

- [x] 3. Implement input validation and rate limiting
  - [x] 3.1 Implement input sanitization service
    - Create `backend/app/services/sanitizer.py`
    - Implement `sanitize_input(message: str) -> str` that strips/escapes known prompt injection patterns (system prompt overrides, delimiter escapes, "ignore previous instructions" patterns)
    - Implement validation: reject messages > 2000 chars, reject non-string content, reject binary/file data
    - Ensure error responses never echo back the invalid input content
    - _Requirements: 10.1, 10.2, 10.5, 8.2, 8.4_

  - [x] 3.2 Implement per-IP rate limiter
    - Create `backend/app/services/rate_limiter.py`
    - Implement `RateLimitEntry` dataclass with sliding window tracking (list of timestamps)
    - Implement `RateLimiter` class with `is_rate_limited(ip: str)` and `record_request(ip: str)` methods
    - Default: 20 requests per minute per IP, 60-second sliding window
    - _Requirements: 10.3_

  - [ ]* 3.3 Write property test for per-IP rate limiting
    - **Property 11: Per-IP Rate Limiting**
    - Test that for any single IP, after 20 requests within 60 seconds, subsequent requests are rejected
    - Use Hypothesis to generate request sequences with varying timestamps and verify rate limit enforcement
    - **Validates: Requirements 10.3**

  - [ ]* 3.4 Write property test for input validation without echo
    - **Property 9: Input Validation Without Echo**
    - Test that for any invalid input (oversized, non-text, malformed), the error response does not contain the original input
    - Use Hypothesis to generate invalid inputs and verify they are not echoed in error responses
    - **Validates: Requirements 8.2, 8.4, 10.2, 10.5**

  - [ ]* 3.5 Write property test for prompt injection sanitization
    - **Property 10: Prompt Injection Sanitization**
    - Test that for any message containing known injection patterns, the sanitized output does not contain the raw injection payload
    - Use Hypothesis to generate messages with embedded injection patterns and verify sanitization
    - **Validates: Requirements 10.1**

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement LangGraph nodes
  - [x] 5.1 Implement IntentClassifier node
    - Create `backend/app/nodes/intent_classifier.py`
    - Implement `intent_classifier_node(state: ChatState) -> ChatState`
    - Build classification prompt with supported intents (draw_diagram, generate_animation, general_response)
    - Call LLM via ProviderRotator with structured output (IntentClassification schema)
    - Parse response and update state: current_intent, intent_confidence, top_intents
    - Handle combined_message (original + clarification) for re-classification
    - _Requirements: 1.1, 1.2, 1.3, 1.4_

  - [ ]* 5.2 Write property test for IntentClassifier output validity
    - **Property 1: IntentClassifier Output Validity**
    - Test that for any non-empty message, the output has a valid intent from {draw_diagram, generate_animation, general_response}, confidence in [0.0, 1.0], and top_intents list of 1-3 entries
    - Mock LLM responses with Hypothesis-generated structured outputs and verify validation
    - **Validates: Requirements 1.1, 1.2**

  - [x] 5.3 Implement confidence-based routing function
    - Create `backend/app/nodes/routing.py`
    - Implement `route_decision(state: ChatState) -> str` that returns "execute" if confidence >= 0.7, "clarify" if confidence < 0.7 AND clarification_count < 3, "execute" if clarification_count >= 3
    - This is the conditional edge function for the LangGraph graph
    - _Requirements: 1.3, 1.4, 2.4_

  - [ ]* 5.4 Write property test for confidence routing invariant
    - **Property 2: Confidence Routing Invariant**
    - Test that routing is deterministic: confidence >= 0.7 → execute, confidence < 0.7 AND count < 3 → clarify, count >= 3 → execute regardless of confidence
    - Use Hypothesis to generate all combinations of confidence [0.0, 1.0] and clarification_count [0, 3]
    - **Validates: Requirements 1.3, 1.4, 2.4**

  - [x] 5.5 Implement ClarificationAgent node
    - Create `backend/app/nodes/clarification_agent.py`
    - Implement `clarification_agent_node(state: ChatState) -> ChatState`
    - Increment clarification_count by 1
    - If clarification_count >= 3: set route_decision to "execute" with highest-scored intent
    - Otherwise: generate clarification question presenting top intent candidates via LLM
    - Update combined_message with clarification history
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [ ]* 5.6 Write property test for clarification count monotonic increment
    - **Property 3: Clarification Count Monotonic Increment**
    - Test that each invocation increments clarification_count by exactly 1 and never exceeds 3
    - Use Hypothesis to generate initial states with varying clarification_count values
    - **Validates: Requirements 2.5**

  - [x] 5.7 Implement Executor node
    - Create `backend/app/nodes/executor.py`
    - Implement `executor_node(state: ChatState) -> ChatState`
    - Route to appropriate tool based on current_intent: draw_diagram → mermaid_renderer, generate_animation → manim_renderer, general_response → general_response_tool
    - Set response, diagram_code, manim_code, or error in state
    - Enforce 30-second timeout on LLM calls
    - Handle tool failures with descriptive error messages
    - _Requirements: 3.1, 4.1, 5.1, 5.2_

- [x] 6. Implement execution tools
  - [x] 6.1 Implement Mermaid Renderer tool
    - Create `backend/app/tools/mermaid_renderer.py`
    - Implement `mermaid_renderer(message: str, diagram_type: str | None, rotator: LLMProviderRotator) -> MermaidResult`
    - Auto-detect or use specified diagram type (flowchart, sequence, classDiagram)
    - Build prompt with Mermaid.js syntax rules for the target type
    - Validate generated code starts with correct diagram type keyword
    - Basic structural validation (matching brackets, valid node syntax)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [ ]* 6.2 Write property test for Mermaid diagram type matching
    - **Property 4: Mermaid Diagram Type Matching**
    - Test that for any request specifying a diagram type from {flowchart, sequence, classDiagram}, the generated code begins with the corresponding keyword
    - Use Hypothesis to generate diagram type selections and verify output prefix
    - **Validates: Requirements 3.4**

  - [x] 6.3 Implement Manim Renderer tool
    - Create `backend/app/tools/manim_renderer.py`
    - Implement `manim_renderer(message: str, rotator: LLMProviderRotator) -> ManimResult`
    - Build prompt with Manim library constraints
    - Validate with `ast.parse()` — set is_valid_syntax accordingly
    - Check imports are only from manim + Python standard library
    - Return error details if validation fails
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [ ]* 6.4 Write property test for Manim code validity
    - **Property 5: Manim Code Validity**
    - Test that for any generated Manim code, it passes ast.parse() and all imports reference only manim or stdlib
    - Use Hypothesis to generate valid/invalid Python code snippets and verify validation logic
    - **Validates: Requirements 4.1, 4.2, 4.3**

  - [x] 6.5 Implement General Response tool
    - Create `backend/app/tools/general_response.py`
    - Implement `general_response(message: str, rotator: LLMProviderRotator) -> str`
    - Call LLM with user message for text response generation
    - Enforce 30-second timeout
    - Retry with next provider on failure
    - _Requirements: 5.1, 5.2, 5.3_

- [x] 7. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Assemble LangGraph pipeline and FastAPI gateway
  - [x] 8.1 Assemble LangGraph state graph
    - Create `backend/app/graph.py`
    - Define StateGraph with ChatState
    - Add nodes: intent_classifier, clarification_agent, executor
    - Add conditional edges: intent_classifier → route_decision → (executor | clarification_agent)
    - Add edge: clarification_agent → intent_classifier (for re-classification loop)
    - Add edge: executor → END
    - Compile graph and export `invoke_graph(message: str) -> ChatState`
    - _Requirements: 1.3, 1.4, 2.3, 2.4_

  - [x] 8.2 Implement FastAPI application with endpoints
    - Create `backend/app/main.py`
    - Implement `POST /api/chat` endpoint: validate input → sanitize → invoke graph → return ChatResponse
    - Implement `GET /api/health` endpoint: return provider availability status
    - Add CORS middleware with configurable allowed origins
    - Integrate rate limiter as middleware/dependency
    - Add request logging to stdout (timestamp, intent, confidence, provider, duration)
    - Return HTTP 400 for invalid input, HTTP 429 for rate limit, HTTP 503 for all providers unavailable, HTTP 500 for unhandled errors (generic message)
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 10.4_

  - [ ]* 8.3 Write property test for response structure completeness
    - **Property 8: Response Structure Completeness**
    - Test that for any successful request, the response JSON contains all required fields with correct types
    - Use Hypothesis to generate valid messages and verify response schema
    - **Validates: Requirements 8.3**

  - [ ]* 8.4 Write property test for request independence (statelessness)
    - **Property 7: Request Independence (Statelessness)**
    - Test that for any two sequential requests, the second response is independent of the first request's content
    - Use Hypothesis to generate pairs of messages and verify no state leakage
    - **Validates: Requirements 7.1**

  - [ ]* 8.5 Write integration tests for full pipeline
    - Test end-to-end: message → classification → execution → response
    - Test clarification flow: low confidence → clarification → re-classification → execution
    - Test provider failover: mock 429 → verify next provider used
    - Test rate limiting: 21st request returns 429
    - Test CORS: only allowed origins get responses
    - _Requirements: 1.3, 2.3, 6.3, 8.5, 10.3_

- [x] 9. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Implement React Chat Frontend
  - [x] 10.1 Implement API service and ChatApp root component
    - Create `frontend/src/services/api.ts` with `sendMessage(message: string): Promise<ChatResponse>` function
    - Handle API errors and return user-friendly error messages
    - Create `frontend/src/components/ChatApp.tsx` as root component managing ChatState (messages array, isLoading, error)
    - Wire up message sending: user input → API call → append response to messages
    - _Requirements: 9.1, 9.7_

  - [x] 10.2 Implement MessageList and MessageBubble components
    - Create `frontend/src/components/MessageList.tsx` — scrollable container for messages, auto-scroll to bottom
    - Create `frontend/src/components/MessageBubble.tsx` — distinct styling for user vs bot messages
    - Display intent and confidence metadata on bot messages
    - Handle clarification messages as regular bot messages
    - _Requirements: 9.2, 9.5_

  - [x] 10.3 Implement MermaidDiagram and CodeBlock components
    - Create `frontend/src/components/MermaidDiagram.tsx` — render Mermaid.js code inline using mermaid library
    - Initialize mermaid with appropriate config, render diagram_code when present in response
    - Create `frontend/src/components/CodeBlock.tsx` — syntax-highlighted code display with copy-to-clipboard button
    - Use react-syntax-highlighter for Python (Manim code) highlighting
    - _Requirements: 9.3, 9.4_

  - [x] 10.4 Implement ChatInput and LoadingIndicator components
    - Create `frontend/src/components/ChatInput.tsx` — text input field + send button, submit on Enter key
    - Disable input while loading
    - Create `frontend/src/components/LoadingIndicator.tsx` — visual indicator shown while waiting for API response
    - _Requirements: 9.1, 9.6_

  - [ ]* 10.5 Write frontend unit tests
    - Test ChatInput renders input field and send button
    - Test MessageBubble renders user vs bot messages with distinct styling
    - Test MermaidDiagram triggers mermaid rendering
    - Test CodeBlock shows syntax highlighting and copy button
    - Test LoadingIndicator appears during API calls
    - Test error messages display on API failure
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.6, 9.7_

- [x] 11. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- Backend uses Python (LangGraph + FastAPI), frontend uses TypeScript (React + Vite)
- LLM calls should be mocked in unit/property tests for determinism
- Integration tests may use real providers with low iteration counts
- All API keys stored in environment variables only — never in code

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.3"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["2.1", "3.1", "3.2"] },
    { "id": 3, "tasks": ["2.2", "2.3", "3.3", "3.4", "3.5"] },
    { "id": 4, "tasks": ["5.1", "5.3", "5.5", "5.7"] },
    { "id": 5, "tasks": ["5.2", "5.4", "5.6", "6.1", "6.3", "6.5"] },
    { "id": 6, "tasks": ["6.2", "6.4"] },
    { "id": 7, "tasks": ["8.1"] },
    { "id": 8, "tasks": ["8.2"] },
    { "id": 9, "tasks": ["8.3", "8.4", "8.5"] },
    { "id": 10, "tasks": ["10.1"] },
    { "id": 11, "tasks": ["10.2", "10.3", "10.4"] },
    { "id": 12, "tasks": ["10.5"] }
  ]
}
```
