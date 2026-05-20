# Implementation Plan: LangGraph AI Chatbot

## Overview

This implementation plan covers the full build of the LangGraph AI Chatbot system: Python backend (LangGraph + FastAPI), React frontend, Redis/Vector store integration, and end-to-end testing. Tasks are ordered by dependency — infrastructure first, then core graph nodes, then API layer, then frontend, then integration tests.

## Tasks

- [ ] 1. Project Setup & Core Infrastructure
  - [ ] 1.1 Initialize Python backend project with pyproject.toml (langgraph, fastapi, uvicorn, redis, chromadb, pydantic, httpx, sse-starlette, langchain-openai, langchain-google-genai, langchain-mistralai)
  - [ ] 1.2 Initialize React frontend project with Vite + TypeScript (recharts, mermaid)
  - [ ] 1.3 Create docker-compose.yml with Redis, Chroma/Qdrant, and PostgreSQL services
  - [ ] 1.4 Create backend project structure (app/, graph/, api/, memory/, llm/, tools/ directories)
  - [ ] 1.5 Create app/config.py with environment variable settings (GROQ_API_KEY, CEREBRAS_API_KEY, GOOGLE_AI_KEY, OPENROUTER_API_KEY, GITHUB_TOKEN, MISTRAL_API_KEY, Redis URL, vector store URL, CORS origins, rate limits)
- [ ] 2. LangGraph State & Graph Definition
  - [ ] 2.1 Define ChatState TypedDict in app/graph/state.py with all fields (messages, session_id, request_id, intent fields, validation fields, execution fields, suggestions, user_profile, node_trace, llm_calls, routing control, streaming)
  - [ ] 2.2 Implement graph construction in app/graph/builder.py (build_chatbot_graph function with all 7 nodes and conditional edges)
  - [ ] 2.3 Implement routing functions in app/graph/routing.py (route_after_classification with 0.7 threshold and max clarification check, route_after_validation with 0.8 threshold)
  - [ ] 2.4 Write unit tests for routing functions with boundary values (0.69, 0.70, 0.71 confidence; clarification_count 0, 2, 3)
- [ ] 3. IntentClassifier Node
  - [ ] 3.1 Define IntentClassification Pydantic model with structured output schema (intent, confidence, top_intents, reasoning)
  - [ ] 3.2 Define SUPPORTED_INTENTS list (draw_diagram, explain_concept, analyze_data, generate_code, web_search, summarize, compare, general_chat)
  - [ ] 3.3 Implement intent_classifier_node async function with LLM structured output call, context window (last 5 messages), and trace recording
  - [ ] 3.4 Write unit tests with mocked LLM responses verifying confidence in [0.0, 1.0] and valid intent output
- [ ] 4. ClarificationAgent Node
  - [ ] 4.1 Implement clarification_agent_node with two modes: ambiguous intent (presents top candidates) and missing data (asks for specific fields)
  - [ ] 4.2 Implement clarification_count increment logic and max-3 termination guard
  - [ ] 4.3 Write unit tests verifying clarification_count increments, message generation, and loop termination
- [ ] 5. DataValidator Node
  - [ ] 5.1 Define required fields mapping per intent type (e.g., draw_diagram requires diagram_type, analyze_data requires data_source)
  - [ ] 5.2 Implement data_validator_node with field presence and type checking, output ValidationResult
  - [ ] 5.3 Write unit tests for each intent type with valid/invalid/missing field scenarios
- [ ] 6. Executor Node (Async Fan-out)
  - [ ] 6.1 Create TOOL_REGISTRY mapping intents to tool function lists in app/tools/registry.py
  - [ ] 6.2 Implement executor_node with asyncio.gather for parallel tool execution and return_exceptions=True
  - [ ] 6.3 Implement result aggregation logic (separate successful/failed results, calculate confidence ratio)
  - [ ] 6.4 Implement tool stub functions (web_search, code_interpreter, diagram_generator, knowledge_retrieval) with proper async signatures
  - [ ] 6.5 Write unit tests verifying parallel execution, partial failure handling, and confidence calculation
- [ ] 7. ProactiveSuggestion Node
  - [ ] 7.1 Implement proactive_suggestion_node with LLM structured output for generating 2-3 suggestions
  - [ ] 7.2 Implement suggestion validation (ensure all intent_hints are in SUPPORTED_INTENTS)
  - [ ] 7.3 Write unit tests verifying suggestion count (2-3), valid intent_hints, and relevance_score range
- [ ] 8. Persona & Tone Adapter Node
  - [ ] 8.1 Define tone_rules and detail_rules mappings for beginner/intermediate/expert profiles
  - [ ] 8.2 Implement persona_tone_adapter_node with profile-based LLM prompt construction
  - [ ] 8.3 Write unit tests verifying different profiles produce appropriate adaptation prompts
- [ ] 9. AuditLog Node
  - [ ] 9.1 Implement audit_log_node with trace collection, confidence aggregation, and reasoning summary generation
  - [ ] 9.2 Implement _generate_reasoning_summary helper function
  - [ ] 9.3 Implement persist_audit_entry function (PostgreSQL async write)
  - [ ] 9.4 Write unit tests verifying audit completeness (all nodes captured, timestamps present, no PII)
- [ ] 10. LLM Provider Rotation Management
  - [ ] 10.1 Define ProviderConfig dataclass and FREE_PROVIDERS list with configs for Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, Mistral (base_url, model, rpm/rpd limits, priority)
  - [ ] 10.2 Implement LLMProviderRotator._get_available_providers with rate limit tracking (RPM/RPD counters, minute/day reset logic, cooldown check)
  - [ ] 10.3 Implement LLMProviderRotator._create_llm_client factory (OpenAI-compatible for most, Google GenAI SDK for AI Studio)
  - [ ] 10.4 Implement LLMProviderRotator.invoke with round-robin rotation, 429 detection, cooldown marking, and automatic next-provider failover
  - [ ] 10.5 Implement LLMProviderRotator.invoke_with_structured_output for providers supporting structured output, with JSON-mode fallback
  - [ ] 10.6 Implement GET /api/providers/status endpoint showing provider health, usage counts, and availability
  - [ ] 10.7 Write unit tests with mocked providers verifying: rotation order, rate limit detection, cooldown behavior, all-providers-exhausted error
- [ ] 11. Memory Management
  - [ ] 11.1 Implement MemoryManager.save_session and load_session (Redis with TTL)
  - [ ] 11.2 Implement MemoryManager.store_memory (Chroma/Qdrant document embedding)
  - [ ] 11.3 Implement MemoryManager.recall_memories (semantic search with user_id filter)
  - [ ] 11.4 Implement MemoryManager.update_user_profile (adaptive learning logic)
  - [ ] 11.5 Implement Redis fallback (in-memory state when Redis unavailable)
  - [ ] 11.6 Write integration tests for save/load cycle and memory retrieval
- [ ] 12. FastAPI Gateway & SSE Streaming
  - [ ] 12.1 Create FastAPI app with CORS middleware, rate limiting middleware in app/main.py
  - [ ] 12.2 Define request/response Pydantic schemas in app/api/schemas.py (ChatRequest, ChatResponse, AuditEntry)
  - [ ] 12.3 Implement POST /api/chat SSE streaming endpoint with event_generator using graph.astream_events
  - [ ] 12.4 Implement GET /api/audit/{request_id} endpoint for reasoning retrieval
  - [ ] 12.5 Implement session management (create/load session from Redis on each request)
  - [ ] 12.6 Write integration tests for SSE streaming (verify event order: partial, suggestion, complete)
- [ ] 13. Frontend - Chat UI & Streaming
  - [ ] 13.1 Create useChatStream hook with SSE event parsing (partial, suggestion, complete event types)
  - [ ] 13.2 Create ChatWindow component with message list and input field
  - [ ] 13.3 Create MessageBubble component with streaming indicator for in-progress messages
  - [ ] 13.4 Create StreamingIndicator component showing partial results as they arrive
  - [ ] 13.5 Create SuggestionChips component displaying clickable proactive suggestions
- [ ] 14. Frontend - Reasoning Panel & Visualization
  - [ ] 14.1 Create useAuditLog hook for fetching audit data from GET /api/audit/{request_id}
  - [ ] 14.2 Create ReasoningPanel component with Show reasoning toggle
  - [ ] 14.3 Implement Mermaid.js flow diagram generation from nodes_visited array
  - [ ] 14.4 Create ConfidenceBar component showing confidence score visualization
  - [ ] 14.5 Integrate Recharts for any data visualization responses
- [ ] 15. Integration & End-to-End Testing
  - [ ] 15.1 Write end-to-end test: happy path (high confidence, validate, execute, suggest, adapt, log)
  - [ ] 15.2 Write end-to-end test: clarification path (low confidence, clarify, re-classify, execute)
  - [ ] 15.3 Write end-to-end test: max clarification fallback (3 clarifications, force execute)
  - [ ] 15.4 Write end-to-end test: tool failure resilience (1 of 3 tools fails, partial result returned)
  - [ ] 15.5 Write property-based tests for confidence routing invariant (Hypothesis)
  - [ ] 15.6 Write property-based tests for audit completeness (Hypothesis)

## Task Dependency Graph

```json
{
  "waves": [
    {
      "wave": 1,
      "tasks": [1],
      "description": "Project setup and infrastructure"
    },
    {
      "wave": 2,
      "tasks": [2, 10, 11],
      "description": "Core state definition, LLM provider, and memory management"
    },
    {
      "wave": 3,
      "tasks": [3, 4, 5],
      "description": "Input processing nodes (IntentClassifier, ClarificationAgent, DataValidator)"
    },
    {
      "wave": 4,
      "tasks": [6],
      "description": "Executor node with async fan-out"
    },
    {
      "wave": 5,
      "tasks": [7, 8, 9],
      "description": "Output processing nodes (Suggestion, Tone Adapter, AuditLog)"
    },
    {
      "wave": 6,
      "tasks": [12],
      "description": "FastAPI gateway and SSE streaming"
    },
    {
      "wave": 7,
      "tasks": [13, 14],
      "description": "Frontend components (Chat UI, Reasoning Panel)"
    },
    {
      "wave": 8,
      "tasks": [15],
      "description": "Integration and end-to-end testing"
    }
  ]
}
```

## Notes

- Tasks 3-9 (graph nodes) can be developed in parallel once Task 2 (state definition) is complete, but testing the full flow requires all nodes.
- Frontend tasks (13-14) can start once the API schemas are defined (Task 12.2), even before full backend implementation.
- Property-based tests (15.5, 15.6) use the Hypothesis library and test the correctness properties defined in the design document.
- All LLM-dependent tests should use mocked responses to avoid API costs and flakiness.
