# Design Document: LangGraph AI Chatbot

## Overview

This system is an AI chatbot built on LangGraph's state machine orchestration framework. It processes text-only input through a pipeline of specialized agent nodes — intent classification, data validation, execution, and response generation — with confidence-based routing, proactive suggestions, async tool execution with streaming, and full audit logging for explainability.

The architecture follows a directed graph pattern where each node performs a specific function and outputs a confidence score. Low-confidence results trigger clarification flows rather than guessing. After execution, a proactive suggestion engine analyzes results and recommends next steps. The entire reasoning chain is logged for debugging and user transparency.

The backend is Python (FastAPI + LangGraph), the frontend is React with Recharts and Mermaid.js for visualization, Redis handles short-term conversational state, and Chroma/Qdrant provides long-term vector memory. LLM inference uses a rotation strategy across multiple free API providers (Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, Mistral) with automatic rate limit tracking and failover.

## Architecture

### System-Level Architecture

```mermaid
graph TD
    subgraph Frontend["Frontend (React + TypeScript)"]
        UI[Chat UI]
        VIZ[Visualizer - Recharts + Mermaid.js]
        STREAM[SSE Stream Handler]
        AUDIT_UI[Reasoning Toggle Panel]
    end

    subgraph Backend["Backend (FastAPI + Python)"]
        API[FastAPI Gateway]
        WS[WebSocket / SSE Endpoint]
        AUTH[Auth Middleware]
    end

    subgraph LangGraph["LangGraph State Machine"]
        IC[IntentClassifier Node]
        CA[ClarificationAgent Node]
        DV[DataValidator Node]
        EX[Executor Node]
        PSE[ProactiveSuggestion Node]
        PTA[Persona & Tone Adapter Node]
        AL[AuditLog Node]
    end

    subgraph Storage["Storage Layer"]
        REDIS[(Redis - Short-term State)]
        VECTOR[(Chroma/Qdrant - Long-term Memory)]
        PGDB[(PostgreSQL - Audit Logs)]
    end

    subgraph LLM["LLM Providers (Free API Rotation)"]
        OR[OpenRouter - Free Models]
        GAS[Google AI Studio - Gemini]
        GROQ[Groq - Llama/Qwen]
        CEREBRAS[Cerebras - Fast Inference]
        GH[GitHub Models - GPT-4o/Llama]
        MISTRAL[Mistral - Free Tier]
        ROT[ProviderRotator - Round Robin + Health Check]
    end

    UI --> API
    API --> IC
    IC -->|confidence >= 0.7| DV
    IC -->|confidence < 0.7| CA
    CA --> IC
    DV -->|valid| EX
    DV -->|missing data| CA
    EX --> PSE
    PSE --> PTA
    PTA --> AL
    AL --> API
    API --> STREAM
    STREAM --> UI

    EX --> REDIS
    EX --> VECTOR
    AL --> PGDB
    IC --> ROT
    EX --> ROT
    ROT --> OR
    ROT --> GAS
    ROT --> GROQ
    ROT --> CEREBRAS
    ROT --> GH
    ROT --> MISTRAL
```

### Request Flow Sequence

```mermaid
sequenceDiagram
    participant User
    participant Frontend as React Frontend
    participant API as FastAPI
    participant Graph as LangGraph Engine
    participant IC as IntentClassifier
    participant DV as DataValidator
    participant CA as ClarificationAgent
    participant EX as Executor
    participant PSE as ProactiveSuggestion
    participant PTA as PersonaToneAdapter
    participant AL as AuditLog
    participant LLM as LLM Provider
    participant Redis as Redis
    participant Vector as Chroma/Qdrant

    User->>Frontend: Send text message
    Frontend->>API: POST /chat (SSE)
    API->>Graph: invoke(state)
    Graph->>IC: classify_intent(message)
    IC->>LLM: Classify intent + confidence
    LLM-->>IC: {intent, confidence}
    
    alt confidence >= 0.7
        IC->>DV: validate_data(intent, message)
        alt data valid
            DV->>EX: execute(intent, params)
            EX->>LLM: Execute tools async
            EX->>Redis: Cache intermediate state
            EX->>Vector: Query/store memory
            EX-->>Frontend: Stream partial results (SSE)
            EX->>PSE: analyze_results(execution_output)
            PSE->>LLM: Generate suggestions
            PSE->>PTA: adapt_tone(response, suggestions, user_profile)
            PTA->>AL: log_chain(full_trace)
            AL-->>API: Final response + suggestions
            API-->>Frontend: SSE complete
        else data missing
            DV->>CA: request_clarification(missing_fields)
            CA-->>API: Clarification question
            API-->>Frontend: Ask user for more info
        end
    else confidence < 0.7
        IC->>CA: ambiguous_intent(top_intents)
        CA-->>API: Disambiguation question
        API-->>Frontend: Ask user to clarify
    end
    
    Frontend-->>User: Display response + suggestions
```

## Components and Interfaces

### Component 1: IntentClassifier Node

**Purpose**: Classifies user input into actionable intents with a confidence score. Routes to ClarificationAgent when confidence is below threshold.

**Interface**:
```python
class IntentClassifierNode:
    async def classify(self, state: ChatState) -> ChatState:
        """
        Classify user message into intent with confidence score.
        Routes based on confidence threshold.
        """
        ...

class IntentResult(BaseModel):
    intent: str                    # e.g., "draw_diagram", "explain_concept", "analyze_data"
    confidence: float              # 0.0 - 1.0
    top_intents: list[ScoredIntent]  # Top-k intents with scores
    reasoning: str                 # Why this intent was chosen
```

**Responsibilities**:
- Parse user message and conversation context
- Call LLM with structured output for intent classification
- Output confidence score for routing decisions
- Maintain list of supported intents

---

### Component 2: ClarificationAgent Node

**Purpose**: Generates targeted clarification questions when intent is ambiguous or required data is missing.

**Interface**:
```python
class ClarificationAgentNode:
    async def clarify(self, state: ChatState) -> ChatState:
        """
        Generate clarification question based on ambiguity type.
        """
        ...

class ClarificationRequest(BaseModel):
    reason: Literal["low_confidence", "missing_data"]
    ambiguous_intents: list[ScoredIntent] | None
    missing_fields: list[str] | None
    question: str  # Generated clarification question
```

**Responsibilities**:
- Generate natural-language clarification questions
- Present disambiguation options for low-confidence intents
- Request specific missing data fields
- Track clarification attempts (max 3 before fallback)

---

### Component 3: DataValidator Node

**Purpose**: Validates that all required parameters for the classified intent are present and well-formed.

**Interface**:
```python
class DataValidatorNode:
    async def validate(self, state: ChatState) -> ChatState:
        """
        Validate required fields for the classified intent.
        """
        ...

class ValidationResult(BaseModel):
    is_valid: bool
    missing_fields: list[str]
    invalid_fields: dict[str, str]  # field -> error message
    confidence: float
```

**Responsibilities**:
- Define required/optional fields per intent type
- Validate field types and constraints
- Report missing or invalid fields
- Output validation confidence score

---

### Component 4: Executor Node

**Purpose**: Executes the classified intent using appropriate tools in parallel (async fan-out), streams partial results.

**Interface**:
```python
class ExecutorNode:
    async def execute(self, state: ChatState) -> ChatState:
        """
        Execute intent with async tool fan-out and streaming.
        """
        ...

class ExecutionResult(BaseModel):
    output: Any                    # Tool execution result
    tools_used: list[ToolCall]
    execution_time_ms: int
    confidence: float
    partial_results: list[PartialResult]  # For streaming
```

**Responsibilities**:
- Map intents to tool sets
- Execute multiple tools in parallel (asyncio.gather)
- Stream partial results via SSE
- Aggregate results from parallel tool calls
- Handle tool failures gracefully

---

### Component 5: ProactiveSuggestion Node

**Purpose**: Analyzes execution results and generates contextual next-step suggestions.

**Interface**:
```python
class ProactiveSuggestionNode:
    async def suggest(self, state: ChatState) -> ChatState:
        """
        Analyze results and generate proactive suggestions.
        """
        ...

class Suggestion(BaseModel):
    text: str                      # "Want me to analyze the time trend?"
    intent_hint: str               # Pre-classified intent for quick execution
    relevance_score: float         # How relevant this suggestion is
    category: str                  # "analysis", "visualization", "export", etc.
```

**Responsibilities**:
- Analyze execution output for follow-up opportunities
- Generate 2-3 contextual suggestions
- Score suggestions by relevance
- Pre-classify suggestion intents for quick execution

---

### Component 6: Persona & Tone Adapter Node

**Purpose**: Adjusts response tone and detail level based on user profile (technical level, language preference, interaction history).

**Interface**:
```python
class PersonaToneAdapterNode:
    async def adapt(self, state: ChatState) -> ChatState:
        """
        Adapt response tone based on user profile.
        """
        ...

class UserProfile(BaseModel):
    technical_level: Literal["beginner", "intermediate", "expert"]
    preferred_language: str        # "vi", "en", etc.
    interaction_count: int
    preferred_detail: Literal["concise", "detailed", "step_by_step"]
```

**Responsibilities**:
- Load user profile from Redis/Vector store
- Adjust verbosity: concise for experts, step-by-step for beginners
- Adapt language and terminology
- Update profile based on interaction patterns

---

### Component 7: AuditLog Node

**Purpose**: Logs the entire reasoning chain for debugging and user transparency. Exposes via "Show reasoning" toggle.

**Interface**:
```python
class AuditLogNode:
    async def log(self, state: ChatState) -> ChatState:
        """
        Record full reasoning chain for explainability.
        """
        ...

class AuditEntry(BaseModel):
    request_id: str
    timestamp: datetime
    nodes_visited: list[NodeTrace]
    total_confidence: float
    llm_calls: list[LLMCallTrace]
    tools_used: list[ToolCallTrace]
    reasoning_summary: str
```

**Responsibilities**:
- Capture node execution order and timing
- Record confidence scores at each node
- Log LLM prompts and responses (sanitized)
- Store in PostgreSQL for querying
- Provide summarized reasoning for UI display

---

### Component 8: FastAPI Gateway

**Purpose**: HTTP/SSE bridge between React frontend and LangGraph engine.

**Interface**:
```python
class ChatRouter:
    @router.post("/chat")
    async def chat(request: ChatRequest) -> StreamingResponse:
        """SSE endpoint for chat with streaming."""
        ...

    @router.get("/audit/{request_id}")
    async def get_audit(request_id: str) -> AuditEntry:
        """Retrieve audit log for a specific request."""
        ...

    @router.get("/suggestions/{session_id}")
    async def get_suggestions(session_id: str) -> list[Suggestion]:
        """Get proactive suggestions for current session."""
        ...
```

**Responsibilities**:
- Handle SSE streaming for partial results
- Session management via Redis
- Rate limiting and auth middleware
- Route to LangGraph engine

## Data Models

### ChatState (LangGraph State)

```python
from typing import TypedDict, Annotated
from langgraph.graph import add_messages

class ChatState(TypedDict):
    # Core conversation
    messages: Annotated[list, add_messages]
    session_id: str
    request_id: str
    
    # Intent classification
    current_intent: str | None
    intent_confidence: float
    top_intents: list[dict]  # [{intent, confidence}]
    
    # Data validation
    validated_params: dict
    missing_fields: list[str]
    validation_confidence: float
    
    # Execution
    execution_result: Any | None
    tools_called: list[dict]
    partial_results: list[dict]
    
    # Suggestions
    suggestions: list[dict]
    
    # User profile
    user_profile: dict
    
    # Audit trail
    node_trace: list[dict]  # [{node, timestamp, confidence, duration_ms}]
    llm_calls: list[dict]
    
    # Routing control
    clarification_count: int
    route_decision: str  # "classify", "clarify", "validate", "execute", "suggest", "adapt", "log", "end"
    
    # Streaming
    is_streaming: bool
    stream_chunks: list[str]
```

**Validation Rules**:
- `intent_confidence` must be between 0.0 and 1.0
- `clarification_count` max 3 before fallback to general response
- `session_id` must be valid UUID
- `messages` follows LangGraph message format (HumanMessage, AIMessage, ToolMessage)

---

### Redis State Schema

```python
class SessionState(BaseModel):
    session_id: str
    user_id: str
    created_at: datetime
    last_active: datetime
    message_count: int
    current_state: dict          # Serialized ChatState snapshot
    user_profile: UserProfile
    ttl_seconds: int = 3600      # 1 hour default

# Redis key pattern: "session:{session_id}"
# Redis key pattern: "profile:{user_id}"
```

---

### Vector Memory Schema (Chroma/Qdrant)

```python
class MemoryDocument(BaseModel):
    id: str
    user_id: str
    content: str                  # The actual content to embed
    metadata: dict                # {intent, timestamp, session_id, tools_used}
    embedding: list[float]        # Vector embedding
    created_at: datetime
    relevance_decay: float = 1.0  # Decays over time

# Collection: "user_memories"
# Collection: "conversation_contexts"
```

## Correctness Properties

The following properties must hold for the system to be correct:

### Property 1: Confidence Routing Invariant

**Validates: Requirements 2.1, 2.2**

∀ request r, if IntentClassifier outputs confidence < 0.7, then r MUST be routed to ClarificationAgent (never to Executor directly).

```python
# Property test: for any state with intent_confidence < 0.7,
# route_after_classification must return "clarify" (unless max clarifications reached)
assert route_after_classification(state) == "clarify" \
    when state["intent_confidence"] < 0.7 and state["clarification_count"] < 3
```

### Property 2: Clarification Termination

**Validates: Requirements 3.4, 2.3**

∀ conversation c, clarification_count ≤ 3. After 3 attempts, system MUST produce a fallback response (route to "validate" with best guess).

```python
# Property test: clarification count never exceeds MAX_CLARIFICATIONS
assert state["clarification_count"] <= 3
# After 3 clarifications, routing forces "validate"
assert route_after_classification(state) == "validate" \
    when state["clarification_count"] >= 3
```

### Property 3: Audit Completeness

**Validates: Requirements 9.1, 9.2**

∀ request r that reaches AuditLog node, the audit entry MUST contain all nodes visited, their confidence scores, and timestamps.

```python
# Property test: audit entry nodes_visited matches actual node_trace
assert set(audit_entry["nodes_visited"]) == set(t["node"] for t in state["node_trace"])
assert all("timestamp" in t and "confidence" in t for t in state["node_trace"])
```

### Property 4: Streaming Consistency

**Validates: Requirements 6.2, 6.3**

∀ streamed response, the concatenation of all partial_results MUST equal the final complete response content.

```python
# Property test: partial results aggregate to complete result
assert aggregate(state["partial_results"]) == state["execution_result"]["results"]
```

### Property 5: Suggestion Relevance

**Validates: Requirements 7.2, 7.3**

∀ suggestion s generated by ProactiveSuggestion, s.intent_hint MUST be a valid intent in the system's intent registry (SUPPORTED_INTENTS).

```python
# Property test: all suggestion intent_hints are valid
assert all(s["intent_hint"] in SUPPORTED_INTENTS for s in state["suggestions"])
```

### Property 6: Tone Adaptation Idempotency

**Validates: Requirements 8.4**

Applying PersonaToneAdapter twice with the same profile and input MUST produce the same output (deterministic with temperature=0).

```python
# Property test: same input + same profile = same output
result1 = await persona_tone_adapter_node(state)
result2 = await persona_tone_adapter_node(state)
assert result1["messages"] == result2["messages"]
```

### Property 7: State Persistence

**Validates: Requirements 11.2**

∀ session s stored in Redis, restoring s and continuing the conversation MUST produce identical routing decisions as if the conversation never paused.

```python
# Property test: save/load cycle preserves routing-relevant state
saved_state = await memory.load_session(session_id)
assert route_after_classification(saved_state) == route_after_classification(original_state)
```

### Property 8: Async Execution Safety

**Validates: Requirements 5.3, 5.4**

∀ parallel tool executions in Executor, failures in one tool MUST NOT prevent other tools from completing or the aggregate result from being formed.

```python
# Property test: even with N-1 tool failures, result is still formed
assert state["execution_result"] is not None
assert len(state["execution_result"]["results"]) >= 1 or \
       len(state["execution_result"]["failures"]) == len(tools)
```

## Error Handling

### Error Scenario 1: LLM Provider Failure

**Condition**: OpenAI or Anthropic API returns 5xx, timeout, or rate limit error.
**Response**: Retry with exponential backoff (max 3 retries). If primary provider fails, fallback to secondary provider.
**Recovery**: Log failure in audit trail. If both providers fail, return graceful error message to user with retry suggestion.

### Error Scenario 2: Low Confidence Deadlock

**Condition**: ClarificationAgent loops — user keeps providing unclear input after 3 clarification attempts.
**Response**: Break loop after `clarification_count >= 3`. Generate best-effort response with disclaimer.
**Recovery**: Log the ambiguous interaction for model improvement. Suggest user rephrase or provide more context.

### Error Scenario 3: Tool Execution Failure (Async)

**Condition**: One or more tools in parallel fan-out fail (timeout, error, invalid output).
**Response**: Aggregate successful tool results. Mark failed tools in response. Provide partial result to user.
**Recovery**: Log failed tools in audit. Offer to retry failed tools individually.

### Error Scenario 4: Redis Connection Loss

**Condition**: Redis becomes unavailable during session.
**Response**: Fall back to in-memory state for current request. Queue state writes for retry.
**Recovery**: Reconnect with exponential backoff. Replay queued writes on reconnection.

### Error Scenario 5: Vector Store Query Failure

**Condition**: Chroma/Qdrant query times out or returns error.
**Response**: Continue without long-term memory context. Note in audit that memory was unavailable.
**Recovery**: Retry on next request. System remains functional without memory (degraded mode).

## Testing Strategy

### Unit Testing Approach

- Test each node in isolation with mocked LLM responses
- Verify confidence routing logic with boundary values (0.69, 0.70, 0.71)
- Test DataValidator with all intent types and edge cases
- Test PersonaToneAdapter with different user profiles
- Framework: pytest + pytest-asyncio

### Property-Based Testing Approach

**Property Test Library**: Hypothesis (Python)

Key properties to test:
- IntentClassifier always returns confidence in [0.0, 1.0]
- Routing decision is deterministic given same state
- AuditLog captures all visited nodes (no drops)
- Streaming chunks reassemble to complete response
- Suggestion intents are always valid system intents

### Integration Testing Approach

- End-to-end flow tests with real LangGraph execution (mocked LLM)
- Redis state persistence and recovery tests
- SSE streaming tests with FastAPI TestClient
- Concurrent request handling tests
- Failover tests (provider switching, Redis loss)

## Performance Considerations

- **Provider Rotation**: Round-robin across 6 free providers effectively multiplies available rate limits (combined ~180 RPM, ~26,000+ RPD)
- **Priority-Based Selection**: Fastest providers (Groq, Cerebras) are tried first for lower latency
- **Async Fan-out**: Executor runs tools in parallel via `asyncio.gather()` — reduces latency from sequential sum to max(tool_latencies)
- **SSE Streaming**: Partial results sent as they arrive — perceived latency drops significantly
- **Redis Caching**: Session state cached in Redis (sub-ms reads) — avoids DB round-trips per message
- **Vector Search**: Chroma/Qdrant with HNSW index — approximate nearest neighbor in <50ms for 1M documents
- **Connection Pooling**: httpx.AsyncClient with connection pooling for LLM API calls
- **Target Latency**: First token < 500ms (Groq/Cerebras), full response < 5s for typical queries

## Security Considerations

- **API Key Management**: All provider API keys (GROQ_API_KEY, CEREBRAS_API_KEY, GOOGLE_AI_KEY, OPENROUTER_API_KEY, GITHUB_TOKEN, MISTRAL_API_KEY) stored in environment variables, never in code or logs
- **Input Sanitization**: All user text input sanitized before LLM prompts (prevent prompt injection)
- **Audit Log Sanitization**: PII stripped from audit logs before storage
- **Rate Limiting**: Per-user rate limiting on FastAPI gateway (10 req/min default)
- **Session Security**: Session IDs are UUIDs, stored in Redis with TTL
- **CORS**: Strict CORS policy on FastAPI — only allow configured frontend origins
- **Provider Rotation Security**: API keys are never exposed in responses or logs; provider status endpoint only shows usage counts, not keys

## Dependencies

| Dependency | Version | Purpose |
|-----------|---------|---------|
| langgraph | >=0.2.0 | State machine orchestration |
| langchain-openai | >=0.1.0 | OpenAI-compatible API calls (OpenRouter, GitHub Models, Groq, Cerebras) |
| langchain-google-genai | >=2.0.0 | Google AI Studio (Gemini) integration |
| langchain-mistralai | >=0.2.0 | Mistral free tier integration |
| fastapi | >=0.110.0 | HTTP/SSE API gateway |
| uvicorn | >=0.27.0 | ASGI server |
| redis | >=5.0.0 | Short-term state management |
| chromadb | >=0.4.0 | Vector store (option A) |
| qdrant-client | >=1.7.0 | Vector store (option B) |
| pydantic | >=2.0.0 | Data validation and models |
| httpx | >=0.27.0 | Async HTTP client |
| sse-starlette | >=1.6.0 | Server-Sent Events support |
| pytest | >=8.0.0 | Testing framework |
| hypothesis | >=6.0.0 | Property-based testing |


---

## Low-Level Design: LangGraph Graph Definition

### Graph Construction

```python
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.redis import RedisSaver

def build_chatbot_graph() -> StateGraph:
    """
    Construct the LangGraph state machine with all nodes and edges.
    """
    graph = StateGraph(ChatState)

    # Add nodes
    graph.add_node("intent_classifier", intent_classifier_node)
    graph.add_node("clarification_agent", clarification_agent_node)
    graph.add_node("data_validator", data_validator_node)
    graph.add_node("executor", executor_node)
    graph.add_node("proactive_suggestion", proactive_suggestion_node)
    graph.add_node("persona_tone_adapter", persona_tone_adapter_node)
    graph.add_node("audit_log", audit_log_node)

    # Set entry point
    graph.set_entry_point("intent_classifier")

    # Conditional edges from IntentClassifier
    graph.add_conditional_edges(
        "intent_classifier",
        route_after_classification,
        {
            "validate": "data_validator",
            "clarify": "clarification_agent",
        }
    )

    # Conditional edges from DataValidator
    graph.add_conditional_edges(
        "data_validator",
        route_after_validation,
        {
            "execute": "executor",
            "clarify": "clarification_agent",
        }
    )

    # ClarificationAgent always routes back to IntentClassifier (re-evaluate)
    graph.add_edge("clarification_agent", END)  # Returns to user for input

    # Linear flow after execution
    graph.add_edge("executor", "proactive_suggestion")
    graph.add_edge("proactive_suggestion", "persona_tone_adapter")
    graph.add_edge("persona_tone_adapter", "audit_log")
    graph.add_edge("audit_log", END)

    return graph.compile(checkpointer=RedisSaver(redis_url="redis://localhost:6379"))
```


### Routing Functions

```python
def route_after_classification(state: ChatState) -> str:
    """
    Route based on intent confidence score.
    
    Preconditions:
        - state["intent_confidence"] is set and in [0.0, 1.0]
        - state["current_intent"] is set (may be None if very low confidence)
    
    Postconditions:
        - Returns "validate" if confidence >= CONFIDENCE_THRESHOLD
        - Returns "clarify" if confidence < CONFIDENCE_THRESHOLD
        - Returns "clarify" if clarification_count < MAX_CLARIFICATIONS
        - Returns "validate" with best guess if clarification_count >= MAX_CLARIFICATIONS
    
    Loop Invariants: N/A (single decision, no loop)
    """
    CONFIDENCE_THRESHOLD = 0.7
    MAX_CLARIFICATIONS = 3

    if state["intent_confidence"] >= CONFIDENCE_THRESHOLD:
        return "validate"
    
    if state["clarification_count"] >= MAX_CLARIFICATIONS:
        # Force proceed with best guess after max clarifications
        return "validate"
    
    return "clarify"


def route_after_validation(state: ChatState) -> str:
    """
    Route based on validation result.
    
    Preconditions:
        - state["missing_fields"] is set (may be empty list)
        - state["validation_confidence"] is set
    
    Postconditions:
        - Returns "execute" if no missing fields and validation passes
        - Returns "clarify" if missing fields exist
    """
    if not state["missing_fields"] and state["validation_confidence"] >= 0.8:
        return "execute"
    return "clarify"
```


### Node Implementations

#### IntentClassifier Node

```python
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
import time

SUPPORTED_INTENTS = [
    "draw_diagram",
    "explain_concept", 
    "analyze_data",
    "generate_code",
    "web_search",
    "summarize",
    "compare",
    "general_chat",
]

class IntentClassification(BaseModel):
    """Structured output for intent classification."""
    intent: str = Field(description="Classified intent from supported list")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score")
    top_intents: list[dict] = Field(description="Top 3 intents with scores")
    reasoning: str = Field(description="Brief reasoning for classification")


async def intent_classifier_node(state: ChatState) -> ChatState:
    """
    Classify user intent with confidence scoring.
    
    Preconditions:
        - state["messages"] has at least one HumanMessage
        - LLM provider is available
    
    Postconditions:
        - state["current_intent"] is set to a valid intent string
        - state["intent_confidence"] is in [0.0, 1.0]
        - state["top_intents"] contains top-k scored intents
        - state["node_trace"] is appended with this node's trace
    
    Algorithm:
        1. Extract last user message and conversation context
        2. Call LLM with structured output schema
        3. Parse confidence score and intent
        4. Record trace entry
        5. Return updated state
    """
    start_time = time.time()
    
    # Use provider rotator instead of direct OpenAI
    rotator = LLMProviderRotator()
    
    # Build classification prompt
    last_message = state["messages"][-1].content
    context_messages = state["messages"][-5:]  # Last 5 messages for context
    
    system_prompt = f"""Classify the user's intent into one of: {SUPPORTED_INTENTS}.
    Provide a confidence score (0.0-1.0) and your top 3 intent candidates.
    Consider conversation context for disambiguation.
    Respond in JSON format: {{"intent": "...", "confidence": 0.0, "top_intents": [...], "reasoning": "..."}}"""
    
    result: IntentClassification = await rotator.invoke_with_structured_output(
        [SystemMessage(content=system_prompt), *context_messages],
        schema=IntentClassification,
    )
    
    duration_ms = int((time.time() - start_time) * 1000)
    
    # Update state
    trace_entry = {
        "node": "intent_classifier",
        "timestamp": time.time(),
        "confidence": result.confidence,
        "duration_ms": duration_ms,
        "output": {"intent": result.intent, "reasoning": result.reasoning},
    }
    
    return {
        "current_intent": result.intent,
        "intent_confidence": result.confidence,
        "top_intents": result.top_intents,
        "node_trace": state.get("node_trace", []) + [trace_entry],
        "llm_calls": state.get("llm_calls", []) + [{
            "node": "intent_classifier",
            "model": "gpt-4o",
            "duration_ms": duration_ms,
        }],
    }
```


#### ClarificationAgent Node

```python
async def clarification_agent_node(state: ChatState) -> ChatState:
    """
    Generate targeted clarification questions.
    
    Preconditions:
        - Either intent_confidence < 0.7 OR missing_fields is non-empty
        - clarification_count < MAX_CLARIFICATIONS (enforced by router)
    
    Postconditions:
        - A clarification message is appended to state["messages"]
        - state["clarification_count"] is incremented by 1
        - state["node_trace"] is appended
    
    Algorithm:
        1. Determine clarification type (ambiguous intent vs missing data)
        2. If ambiguous: present top intents as options
        3. If missing data: ask for specific fields
        4. Generate natural-language question via LLM
        5. Increment clarification counter
    """
    start_time = time.time()
    rotator = LLMProviderRotator()
    
    if state.get("missing_fields"):
        # Missing data clarification
        prompt = f"""The user wants to {state['current_intent']} but is missing: {state['missing_fields']}.
        Ask a natural, concise question to get this information. Be specific."""
    else:
        # Ambiguous intent clarification
        top = state.get("top_intents", [])[:3]
        options = [f"- {i['intent']} ({i['confidence']:.0%})" for i in top]
        prompt = f"""The user's intent is unclear. Top candidates:
        {chr(10).join(options)}
        Ask a brief disambiguation question presenting these as natural options."""
    
    response = await rotator.invoke([SystemMessage(content=prompt)] + state["messages"][-3:])
    
    duration_ms = int((time.time() - start_time) * 1000)
    
    return {
        "messages": [response],
        "clarification_count": state.get("clarification_count", 0) + 1,
        "node_trace": state.get("node_trace", []) + [{
            "node": "clarification_agent",
            "timestamp": time.time(),
            "confidence": None,
            "duration_ms": duration_ms,
            "output": {"reason": "ambiguous_intent" if not state.get("missing_fields") else "missing_data"},
        }],
    }
```


#### Executor Node (Async Fan-out)

```python
import asyncio
from typing import Any

# Tool registry mapping intents to tool sets
TOOL_REGISTRY: dict[str, list[callable]] = {
    "draw_diagram": [generate_mermaid_diagram],
    "analyze_data": [run_code_interpreter, query_database],
    "web_search": [search_web, summarize_results],
    "generate_code": [code_generator, code_validator],
    "explain_concept": [knowledge_retrieval, format_explanation],
}


async def executor_node(state: ChatState) -> ChatState:
    """
    Execute tools in parallel with streaming partial results.
    
    Preconditions:
        - state["current_intent"] is a valid intent in TOOL_REGISTRY
        - state["validated_params"] contains all required parameters
        - state["validation_confidence"] >= 0.8
    
    Postconditions:
        - state["execution_result"] contains aggregated tool outputs
        - state["tools_called"] lists all tools invoked with status
        - state["partial_results"] contains ordered partial outputs
        - Failed tools are marked but don't block successful ones
    
    Algorithm:
        1. Look up tools for current intent
        2. Create async tasks for each tool
        3. Execute all tasks concurrently (asyncio.gather with return_exceptions=True)
        4. Stream partial results as each tool completes
        5. Aggregate all results
        6. Handle individual tool failures gracefully
    
    Loop Invariants:
        - For the aggregation loop: all processed results are either 
          successful outputs or properly wrapped error objects
        - No tool result is lost or duplicated
    """
    start_time = time.time()
    intent = state["current_intent"]
    params = state["validated_params"]
    
    tools = TOOL_REGISTRY.get(intent, [])
    if not tools:
        return {
            "execution_result": {"error": f"No tools registered for intent: {intent}"},
            "tools_called": [],
            "node_trace": state.get("node_trace", []) + [{
                "node": "executor",
                "timestamp": time.time(),
                "confidence": 0.0,
                "duration_ms": 0,
                "output": {"error": "no_tools_found"},
            }],
        }
    
    # Async fan-out: execute all tools in parallel
    async def run_tool(tool_fn, params) -> dict:
        try:
            result = await tool_fn(params)
            return {"tool": tool_fn.__name__, "status": "success", "result": result}
        except Exception as e:
            return {"tool": tool_fn.__name__, "status": "error", "error": str(e)}
    
    tasks = [run_tool(tool, params) for tool in tools]
    tool_results = await asyncio.gather(*tasks)
    
    # Aggregate results
    successful_results = [r for r in tool_results if r["status"] == "success"]
    failed_results = [r for r in tool_results if r["status"] == "error"]
    
    # Calculate execution confidence based on success rate
    confidence = len(successful_results) / len(tool_results) if tool_results else 0.0
    
    duration_ms = int((time.time() - start_time) * 1000)
    
    aggregated_output = {
        "results": [r["result"] for r in successful_results],
        "failures": [{"tool": r["tool"], "error": r["error"]} for r in failed_results],
        "success_rate": confidence,
    }
    
    return {
        "execution_result": aggregated_output,
        "tools_called": tool_results,
        "partial_results": successful_results,  # For streaming
        "node_trace": state.get("node_trace", []) + [{
            "node": "executor",
            "timestamp": time.time(),
            "confidence": confidence,
            "duration_ms": duration_ms,
            "output": {"tools_count": len(tools), "success_count": len(successful_results)},
        }],
    }
```


#### ProactiveSuggestion Node

```python
class SuggestionOutput(BaseModel):
    suggestions: list[dict] = Field(description="2-3 contextual next-step suggestions")

async def proactive_suggestion_node(state: ChatState) -> ChatState:
    """
    Analyze execution results and generate proactive next-step suggestions.
    
    Preconditions:
        - state["execution_result"] is set and non-None
        - state["current_intent"] is set
    
    Postconditions:
        - state["suggestions"] contains 2-3 relevant suggestions
        - Each suggestion has text, intent_hint, relevance_score, category
        - All intent_hints are valid intents in SUPPORTED_INTENTS
    
    Algorithm:
        1. Analyze execution result type and content
        2. Query conversation history for patterns
        3. Call LLM to generate contextual suggestions
        4. Validate that suggested intents exist in registry
        5. Score suggestions by relevance
    """
    start_time = time.time()
    rotator = LLMProviderRotator()
    
    execution_summary = str(state["execution_result"])[:500]  # Truncate for prompt
    
    prompt = f"""Based on the user's request ({state['current_intent']}) and the execution result:
    {execution_summary}
    
    Generate 2-3 proactive follow-up suggestions. Each should:
    - Be a natural question/offer (e.g., "Want me to analyze the time trend?")
    - Map to a valid intent: {SUPPORTED_INTENTS}
    - Be contextually relevant to what was just done
    
    Return as JSON: {{"suggestions": [{{"text": "...", "intent_hint": "...", "relevance_score": 0.0, "category": "..."}}]}}"""
    
    result = await rotator.invoke_with_structured_output(
        [SystemMessage(content=prompt)],
        schema=SuggestionOutput,
    )
    
    # Validate intent_hints
    validated_suggestions = []
    for s in result.suggestions:
        if s.get("intent_hint") in SUPPORTED_INTENTS:
            validated_suggestions.append(s)
    
    duration_ms = int((time.time() - start_time) * 1000)
    
    return {
        "suggestions": validated_suggestions[:3],
        "node_trace": state.get("node_trace", []) + [{
            "node": "proactive_suggestion",
            "timestamp": time.time(),
            "confidence": max((s.get("relevance_score", 0) for s in validated_suggestions), default=0),
            "duration_ms": duration_ms,
            "output": {"suggestion_count": len(validated_suggestions)},
        }],
    }
```


#### Persona & Tone Adapter Node

```python
async def persona_tone_adapter_node(state: ChatState) -> ChatState:
    """
    Adapt response tone and detail level based on user profile.
    
    Preconditions:
        - state["execution_result"] is set
        - state["user_profile"] is loaded (or defaults applied)
        - state["suggestions"] is set
    
    Postconditions:
        - Final response message is appended to state["messages"]
        - Response verbosity matches user_profile.preferred_detail
        - Response language matches user_profile.preferred_language
        - Tone adaptation is idempotent (same profile + input = same output)
    
    Algorithm:
        1. Load user profile (from state or Redis)
        2. Determine adaptation rules based on technical_level
        3. Call LLM to rewrite response with tone constraints
        4. Append adapted response to messages
    """
    start_time = time.time()
    rotator = LLMProviderRotator()
    
    profile = state.get("user_profile", {
        "technical_level": "intermediate",
        "preferred_language": "en",
        "preferred_detail": "detailed",
    })
    
    # Tone rules based on profile
    tone_rules = {
        "beginner": "Use simple language. Explain step-by-step. Avoid jargon. Add examples.",
        "intermediate": "Be clear and informative. Use some technical terms with brief explanations.",
        "expert": "Be concise and direct. Use technical terminology freely. Skip basic explanations.",
    }
    
    detail_rules = {
        "concise": "Keep response under 3 sentences. Bullet points preferred.",
        "detailed": "Provide thorough explanation with context. 1-2 paragraphs.",
        "step_by_step": "Number each step. Include rationale for each step.",
    }
    
    tone = tone_rules.get(profile.get("technical_level", "intermediate"), tone_rules["intermediate"])
    detail = detail_rules.get(profile.get("preferred_detail", "detailed"), detail_rules["detailed"])
    language = profile.get("preferred_language", "en")
    
    execution_result = state["execution_result"]
    suggestions = state.get("suggestions", [])
    
    prompt = f"""Adapt this response for the user:
    
    Raw result: {str(execution_result)[:1000]}
    Suggestions to include: {[s['text'] for s in suggestions]}
    
    Tone: {tone}
    Detail level: {detail}
    Language: {language}
    
    Format the response naturally, incorporating suggestions as follow-up offers."""
    
    response = await rotator.invoke([SystemMessage(content=prompt)])
    
    duration_ms = int((time.time() - start_time) * 1000)
    
    return {
        "messages": [response],
        "node_trace": state.get("node_trace", []) + [{
            "node": "persona_tone_adapter",
            "timestamp": time.time(),
            "confidence": 1.0,
            "duration_ms": duration_ms,
            "output": {"profile_level": profile.get("technical_level")},
        }],
    }
```


#### AuditLog Node

```python
from datetime import datetime

async def audit_log_node(state: ChatState) -> ChatState:
    """
    Record full reasoning chain for explainability.
    
    Preconditions:
        - state["node_trace"] contains entries from all visited nodes
        - state["request_id"] is set
        - state["llm_calls"] is set
    
    Postconditions:
        - Complete audit entry is persisted to PostgreSQL
        - state contains serializable audit summary for UI
        - No PII is stored in audit logs (sanitized)
    
    Algorithm:
        1. Collect all node traces from state
        2. Calculate total confidence (weighted average)
        3. Generate reasoning summary via LLM
        4. Sanitize any PII from traces
        5. Persist to PostgreSQL
        6. Return summary for "Show reasoning" UI toggle
    """
    node_traces = state.get("node_trace", [])
    llm_calls = state.get("llm_calls", [])
    
    # Calculate aggregate confidence
    confidences = [t["confidence"] for t in node_traces if t.get("confidence") is not None]
    total_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    
    # Calculate total duration
    total_duration = sum(t.get("duration_ms", 0) for t in node_traces)
    
    audit_entry = {
        "request_id": state["request_id"],
        "session_id": state["session_id"],
        "timestamp": datetime.utcnow().isoformat(),
        "nodes_visited": [t["node"] for t in node_traces],
        "node_details": node_traces,
        "total_confidence": total_confidence,
        "total_duration_ms": total_duration,
        "llm_calls_count": len(llm_calls),
        "tools_used": [t.get("tool") for t in state.get("tools_called", [])],
        "intent": state.get("current_intent"),
        "clarification_count": state.get("clarification_count", 0),
        "reasoning_summary": _generate_reasoning_summary(node_traces),
    }
    
    # Persist to database (async, non-blocking)
    await persist_audit_entry(audit_entry)
    
    return {
        "node_trace": node_traces + [{
            "node": "audit_log",
            "timestamp": time.time(),
            "confidence": 1.0,
            "duration_ms": 0,
            "output": {"audit_persisted": True},
        }],
    }


def _generate_reasoning_summary(traces: list[dict]) -> str:
    """Generate human-readable reasoning summary from node traces."""
    steps = []
    for t in traces:
        node = t["node"]
        conf = t.get("confidence")
        output = t.get("output", {})
        
        if node == "intent_classifier":
            steps.append(f"Classified intent as '{output.get('intent')}' "
                        f"(confidence: {conf:.0%}). Reason: {output.get('reasoning', 'N/A')}")
        elif node == "executor":
            steps.append(f"Executed {output.get('tools_count', 0)} tools, "
                        f"{output.get('success_count', 0)} succeeded")
        elif node == "clarification_agent":
            steps.append(f"Asked for clarification ({output.get('reason')})")
        elif node == "proactive_suggestion":
            steps.append(f"Generated {output.get('suggestion_count', 0)} suggestions")
        elif node == "persona_tone_adapter":
            steps.append(f"Adapted tone for {output.get('profile_level')} user")
    
    return " → ".join(steps)
```


### FastAPI Streaming Endpoint

```python
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse
import json
import uuid

app = FastAPI()

@app.post("/api/chat")
async def chat_endpoint(request: ChatRequest) -> EventSourceResponse:
    """
    SSE streaming endpoint for chat interactions.
    
    Preconditions:
        - request.message is non-empty string (text only)
        - request.session_id is valid UUID or None (creates new session)
    
    Postconditions:
        - Returns SSE stream with events: "partial", "suggestion", "complete"
        - Session state is persisted to Redis
        - Audit log is created for the request
    
    SSE Event Types:
        - "partial": Intermediate results as they arrive
        - "suggestion": Proactive suggestions after execution
        - "complete": Final adapted response
        - "error": Error information if something fails
        - "audit": Reasoning summary (if requested)
    """
    session_id = request.session_id or str(uuid.uuid4())
    request_id = str(uuid.uuid4())
    
    # Load or create session state
    session_state = await load_session_state(session_id)
    
    # Build initial state
    initial_state: ChatState = {
        "messages": session_state.get("messages", []) + [HumanMessage(content=request.message)],
        "session_id": session_id,
        "request_id": request_id,
        "current_intent": None,
        "intent_confidence": 0.0,
        "top_intents": [],
        "validated_params": {},
        "missing_fields": [],
        "validation_confidence": 0.0,
        "execution_result": None,
        "tools_called": [],
        "partial_results": [],
        "suggestions": [],
        "user_profile": session_state.get("user_profile", {}),
        "node_trace": [],
        "llm_calls": [],
        "clarification_count": session_state.get("clarification_count", 0),
        "route_decision": "classify",
        "is_streaming": True,
        "stream_chunks": [],
    }
    
    async def event_generator():
        """Generate SSE events as graph executes."""
        graph = get_compiled_graph()
        
        async for event in graph.astream_events(initial_state, version="v2"):
            kind = event["event"]
            
            if kind == "on_chain_end" and event.get("name") == "executor":
                # Stream partial results from executor
                data = event.get("data", {}).get("output", {})
                partial = data.get("partial_results", [])
                for p in partial:
                    yield {
                        "event": "partial",
                        "data": json.dumps({"result": p.get("result"), "tool": p.get("tool")}),
                    }
            
            elif kind == "on_chain_end" and event.get("name") == "proactive_suggestion":
                data = event.get("data", {}).get("output", {})
                suggestions = data.get("suggestions", [])
                yield {
                    "event": "suggestion",
                    "data": json.dumps({"suggestions": suggestions}),
                }
            
            elif kind == "on_chain_end" and event.get("name") == "audit_log":
                # Final response
                final_state = event.get("data", {}).get("output", {})
                yield {
                    "event": "complete",
                    "data": json.dumps({
                        "message": final_state.get("messages", [{}])[-1],
                        "request_id": request_id,
                        "session_id": session_id,
                    }),
                }
        
        # Save session state
        await save_session_state(session_id, initial_state)
    
    return EventSourceResponse(event_generator())


@app.get("/api/audit/{request_id}")
async def get_audit_log(request_id: str) -> dict:
    """
    Retrieve audit log for "Show reasoning" toggle.
    
    Returns the full reasoning chain for a specific request.
    """
    audit = await fetch_audit_entry(request_id)
    if not audit:
        raise HTTPException(status_code=404, detail="Audit log not found")
    return audit
```


### Frontend: React SSE Client

```typescript
// hooks/useChatStream.ts
import { useState, useCallback } from 'react';

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  requestId?: string;
  suggestions?: Suggestion[];
  partialResults?: PartialResult[];
}

interface Suggestion {
  text: string;
  intentHint: string;
  relevanceScore: number;
  category: string;
}

interface PartialResult {
  tool: string;
  result: any;
}

export function useChatStream(sessionId: string) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [partialResults, setPartialResults] = useState<PartialResult[]>([]);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);

  const sendMessage = useCallback(async (text: string) => {
    setIsStreaming(true);
    setPartialResults([]);
    setSuggestions([]);

    // Add user message immediately
    setMessages(prev => [...prev, { role: 'user', content: text }]);

    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, session_id: sessionId }),
    });

    const reader = response.body!.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (line.startsWith('event: ')) {
          const eventType = line.slice(7);
          // Next line should be data
          continue;
        }
        if (line.startsWith('data: ')) {
          const data = JSON.parse(line.slice(6));
          handleSSEEvent(data);
        }
      }
    }

    setIsStreaming(false);
  }, [sessionId]);

  const handleSSEEvent = (event: any) => {
    switch (event.type) {
      case 'partial':
        setPartialResults(prev => [...prev, event.data]);
        break;
      case 'suggestion':
        setSuggestions(event.data.suggestions);
        break;
      case 'complete':
        setMessages(prev => [...prev, {
          role: 'assistant',
          content: event.data.message,
          requestId: event.data.request_id,
          suggestions: event.data.suggestions,
        }]);
        break;
    }
  };

  return { messages, isStreaming, partialResults, suggestions, sendMessage };
}
```

### Frontend: Reasoning Panel Component

```typescript
// components/ReasoningPanel.tsx
import React, { useState } from 'react';
import mermaid from 'mermaid';

interface NodeTrace {
  node: string;
  timestamp: number;
  confidence: number | null;
  durationMs: number;
  output: Record<string, any>;
}

interface AuditData {
  requestId: string;
  nodesVisited: string[];
  nodeDetails: NodeTrace[];
  totalConfidence: number;
  totalDurationMs: number;
  reasoningSummary: string;
}

export function ReasoningPanel({ requestId }: { requestId: string }) {
  const [isOpen, setIsOpen] = useState(false);
  const [auditData, setAuditData] = useState<AuditData | null>(null);

  const loadAudit = async () => {
    if (!auditData) {
      const res = await fetch(`/api/audit/${requestId}`);
      const data = await res.json();
      setAuditData(data);
    }
    setIsOpen(!isOpen);
  };

  const generateFlowDiagram = (nodes: string[]): string => {
    const edges = nodes.map((node, i) => 
      i < nodes.length - 1 ? `    ${node} --> ${nodes[i + 1]}` : ''
    ).filter(Boolean).join('\n');
    
    return `graph LR\n${edges}`;
  };

  return (
    <div className="reasoning-panel">
      <button onClick={loadAudit} className="reasoning-toggle">
        {isOpen ? 'Hide' : 'Show'} Reasoning
      </button>
      
      {isOpen && auditData && (
        <div className="reasoning-content">
          <p className="summary">{auditData.reasoningSummary}</p>
          
          <div className="metrics">
            <span>Confidence: {(auditData.totalConfidence * 100).toFixed(0)}%</span>
            <span>Duration: {auditData.totalDurationMs}ms</span>
            <span>Nodes: {auditData.nodesVisited.length}</span>
          </div>
          
          <div className="flow-diagram">
            <MermaidDiagram chart={generateFlowDiagram(auditData.nodesVisited)} />
          </div>
          
          <div className="node-details">
            {auditData.nodeDetails.map((trace, i) => (
              <div key={i} className="trace-entry">
                <strong>{trace.node}</strong>
                {trace.confidence !== null && (
                  <span className="confidence">
                    {(trace.confidence * 100).toFixed(0)}%
                  </span>
                )}
                <span className="duration">{trace.durationMs}ms</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
```


### Memory Management: Redis + Vector Store

```python
import redis.asyncio as redis
from chromadb import AsyncHttpClient
from datetime import datetime, timedelta
import json

class MemoryManager:
    """
    Manages short-term (Redis) and long-term (Chroma/Qdrant) memory.
    
    Short-term: Current session state, user profile, recent context
    Long-term: Conversation embeddings, user preferences over time
    """
    
    def __init__(self, redis_url: str, chroma_url: str):
        self.redis = redis.from_url(redis_url)
        self.chroma = AsyncHttpClient(host=chroma_url)
    
    async def save_session(self, session_id: str, state: dict, ttl: int = 3600) -> None:
        """
        Save session state to Redis with TTL.
        
        Preconditions:
            - session_id is valid UUID string
            - state is JSON-serializable
        
        Postconditions:
            - State is stored at key "session:{session_id}"
            - TTL is set (default 1 hour)
        """
        key = f"session:{session_id}"
        await self.redis.setex(key, ttl, json.dumps(state, default=str))
    
    async def load_session(self, session_id: str) -> dict | None:
        """
        Load session state from Redis.
        
        Returns None if session expired or doesn't exist.
        """
        key = f"session:{session_id}"
        data = await self.redis.get(key)
        return json.loads(data) if data else None
    
    async def store_memory(self, user_id: str, content: str, metadata: dict) -> None:
        """
        Store conversation memory in vector store for long-term retrieval.
        
        Preconditions:
            - content is non-empty string
            - metadata contains at least: intent, session_id, timestamp
        
        Postconditions:
            - Document is embedded and stored in "user_memories" collection
            - Document is retrievable via semantic search
        """
        collection = await self.chroma.get_or_create_collection("user_memories")
        
        await collection.add(
            documents=[content],
            metadatas=[{**metadata, "user_id": user_id, "timestamp": datetime.utcnow().isoformat()}],
            ids=[f"{user_id}_{datetime.utcnow().timestamp()}"],
        )
    
    async def recall_memories(self, user_id: str, query: str, n_results: int = 5) -> list[dict]:
        """
        Retrieve relevant memories via semantic search.
        
        Preconditions:
            - query is non-empty string
            - n_results > 0
        
        Postconditions:
            - Returns up to n_results relevant memories
            - Results are ordered by relevance (most relevant first)
            - Only returns memories belonging to user_id
        """
        collection = await self.chroma.get_or_create_collection("user_memories")
        
        results = await collection.query(
            query_texts=[query],
            n_results=n_results,
            where={"user_id": user_id},
        )
        
        return [
            {"content": doc, "metadata": meta}
            for doc, meta in zip(results["documents"][0], results["metadatas"][0])
        ]
    
    async def update_user_profile(self, user_id: str, interaction_data: dict) -> None:
        """
        Update user profile based on interaction patterns.
        
        Adapts technical_level and preferred_detail over time based on:
        - Message complexity (vocabulary, length)
        - Clarification frequency (more clarifications = lower level)
        - Response feedback (if provided)
        """
        profile_key = f"profile:{user_id}"
        profile_data = await self.redis.get(profile_key)
        profile = json.loads(profile_data) if profile_data else {
            "technical_level": "intermediate",
            "preferred_language": "en",
            "interaction_count": 0,
            "preferred_detail": "detailed",
        }
        
        profile["interaction_count"] += 1
        
        # Adaptive logic: adjust based on patterns
        if interaction_data.get("clarification_count", 0) > 2:
            # User needed many clarifications → might be beginner
            if profile["technical_level"] == "expert":
                profile["technical_level"] = "intermediate"
            elif profile["technical_level"] == "intermediate":
                profile["technical_level"] = "beginner"
        
        await self.redis.set(profile_key, json.dumps(profile))
```


### LLM Provider Abstraction with Failover

```python
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum

class ProviderStatus(Enum):
    HEALTHY = "healthy"
    RATE_LIMITED = "rate_limited"
    DOWN = "down"


@dataclass
class ProviderConfig:
    """Configuration for a single free LLM provider."""
    name: str
    base_url: str
    api_key_env: str           # Environment variable name for API key
    model: str                 # Model identifier
    rpm_limit: int             # Requests per minute limit
    rpd_limit: int             # Requests per day limit
    tpm_limit: int             # Tokens per minute limit
    priority: int = 0          # Lower = higher priority
    supports_structured: bool = True  # Supports structured output
    status: ProviderStatus = ProviderStatus.HEALTHY
    request_count_minute: int = 0
    request_count_day: int = 0
    last_reset_minute: float = 0.0
    last_reset_day: float = 0.0
    cooldown_until: float = 0.0


# Free provider configurations (from github.com/cheahjs/free-llm-api-resources)
FREE_PROVIDERS: list[ProviderConfig] = [
    ProviderConfig(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        model="llama-3.3-70b-versatile",
        rpm_limit=30,
        rpd_limit=1000,
        tpm_limit=12000,
        priority=1,  # Fast inference, good for intent classification
    ),
    ProviderConfig(
        name="cerebras",
        base_url="https://api.cerebras.ai/v1",
        api_key_env="CEREBRAS_API_KEY",
        model="llama-3.3-70b",
        rpm_limit=30,
        rpd_limit=14400,
        tpm_limit=60000,
        priority=2,  # Very fast, good daily limits
    ),
    ProviderConfig(
        name="google_ai_studio",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key_env="GOOGLE_AI_KEY",
        model="gemini-2.5-flash",
        rpm_limit=5,
        rpd_limit=20,
        tpm_limit=250000,
        priority=3,  # High token limit but low RPM
        supports_structured=True,
    ),
    ProviderConfig(
        name="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        model="deepseek/deepseek-v4-flash:free",
        rpm_limit=20,
        rpd_limit=50,
        tpm_limit=100000,
        priority=4,  # Good fallback, many free models
    ),
    ProviderConfig(
        name="github_models",
        base_url="https://models.inference.ai.azure.com",
        api_key_env="GITHUB_TOKEN",
        model="gpt-4o-mini",
        rpm_limit=15,
        rpd_limit=150,
        tpm_limit=150000,
        priority=5,  # Restrictive token limits but reliable
    ),
    ProviderConfig(
        name="mistral",
        base_url="https://api.mistral.ai/v1",
        api_key_env="MISTRAL_API_KEY",
        model="mistral-small-latest",
        rpm_limit=60,
        rpd_limit=10000,
        tpm_limit=500000,
        priority=6,  # High limits, requires phone verification
    ),
]


class LLMProviderRotator:
    """
    Manages multiple free LLM providers with round-robin rotation,
    rate limit tracking, and automatic failover.
    
    Strategy:
        1. Sort providers by priority (lower = preferred)
        2. Skip providers that are rate-limited or down
        3. Track per-provider request counts (RPM/RPD)
        4. Auto-cooldown when rate limit hit (429 response)
        5. Rotate to next available provider on failure
        6. Health check loop resets provider status periodically
    
    Reference: github.com/cheahjs/free-llm-api-resources
    """
    
    def __init__(self, providers: list[ProviderConfig] = None):
        self.providers = providers or FREE_PROVIDERS
        self.current_index = 0
        self.max_retries_per_provider = 2
        self.cooldown_seconds = 60  # Wait 60s after rate limit
    
    def _get_available_providers(self) -> list[ProviderConfig]:
        """
        Get providers sorted by priority, excluding rate-limited/down ones.
        
        Postconditions:
            - Returns only providers with status HEALTHY
            - Providers within rate limits (RPM and RPD)
            - Sorted by priority (ascending)
        """
        now = time.time()
        available = []
        
        for p in self.providers:
            # Reset minute counter if >60s passed
            if now - p.last_reset_minute > 60:
                p.request_count_minute = 0
                p.last_reset_minute = now
            
            # Reset day counter if >86400s passed
            if now - p.last_reset_day > 86400:
                p.request_count_day = 0
                p.last_reset_day = now
            
            # Check cooldown
            if p.cooldown_until > now:
                continue
            
            # Check rate limits
            if p.request_count_minute >= p.rpm_limit:
                continue
            if p.request_count_day >= p.rpd_limit:
                continue
            
            # Reset status if was rate limited and cooldown passed
            if p.status == ProviderStatus.RATE_LIMITED and p.cooldown_until <= now:
                p.status = ProviderStatus.HEALTHY
            
            if p.status == ProviderStatus.HEALTHY:
                available.append(p)
        
        return sorted(available, key=lambda p: p.priority)
    
    def _create_llm_client(self, provider: ProviderConfig) -> BaseChatModel:
        """
        Create a LangChain chat model client for the given provider.
        
        Most free providers use OpenAI-compatible API format.
        Google AI Studio uses its own SDK.
        """
        import os
        api_key = os.getenv(provider.api_key_env, "")
        
        if provider.name == "google_ai_studio":
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(
                model=provider.model,
                google_api_key=api_key,
                temperature=0,
            )
        else:
            # OpenAI-compatible providers (Groq, Cerebras, OpenRouter, GitHub, Mistral)
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                model=provider.model,
                api_key=api_key,
                base_url=provider.base_url,
                temperature=0,
            )
    
    async def invoke(self, messages: list, **kwargs) -> any:
        """
        Invoke LLM with automatic rotation across free providers.
        
        Preconditions:
            - messages is non-empty list of LangChain message objects
            - At least one provider has a valid API key configured
        
        Postconditions:
            - Returns LLM response from first available provider
            - Updates provider request counters
            - Marks providers as rate_limited on 429 errors
            - Raises LLMProviderError only if ALL providers exhausted
        
        Algorithm:
            1. Get available providers (sorted by priority, within rate limits)
            2. Try each provider with retries
            3. On 429/rate limit: mark provider, cooldown, try next
            4. On success: increment counters, return response
            5. If all fail: raise error with context
        """
        available = self._get_available_providers()
        
        if not available:
            raise LLMProviderError(
                "No available providers. All are rate-limited or down. "
                "Try again in 60 seconds."
            )
        
        last_error = None
        for provider in available:
            client = self._create_llm_client(provider)
            
            for attempt in range(self.max_retries_per_provider):
                try:
                    response = await client.ainvoke(messages, **kwargs)
                    
                    # Success: update counters
                    provider.request_count_minute += 1
                    provider.request_count_day += 1
                    
                    return response
                    
                except Exception as e:
                    last_error = e
                    error_str = str(e).lower()
                    
                    # Rate limit detection
                    if "429" in error_str or "rate" in error_str or "quota" in error_str:
                        provider.status = ProviderStatus.RATE_LIMITED
                        provider.cooldown_until = time.time() + self.cooldown_seconds
                        break  # Don't retry, move to next provider
                    
                    # Other errors: retry with backoff
                    await asyncio.sleep(1.0 * (2 ** attempt))
            
            # Provider failed, try next
            continue
        
        raise LLMProviderError(
            f"All {len(available)} providers failed. Last error: {last_error}"
        )
    
    async def invoke_with_structured_output(self, messages: list, schema, **kwargs) -> any:
        """
        Invoke with structured output, only using providers that support it.
        
        Falls back to regular invoke + JSON parsing if no structured providers available.
        """
        available = [p for p in self._get_available_providers() if p.supports_structured]
        
        if not available:
            # Fallback: use any provider with JSON mode prompt
            return await self.invoke(messages, **kwargs)
        
        for provider in available:
            client = self._create_llm_client(provider)
            
            try:
                structured_client = client.with_structured_output(schema)
                response = await structured_client.ainvoke(messages, **kwargs)
                provider.request_count_minute += 1
                provider.request_count_day += 1
                return response
            except Exception as e:
                if "429" in str(e).lower() or "rate" in str(e).lower():
                    provider.status = ProviderStatus.RATE_LIMITED
                    provider.cooldown_until = time.time() + self.cooldown_seconds
                continue
        
        # Final fallback: regular invoke
        return await self.invoke(messages, **kwargs)
    
    def get_status(self) -> list[dict]:
        """Return current status of all providers for monitoring/debugging."""
        return [
            {
                "name": p.name,
                "model": p.model,
                "status": p.status.value,
                "rpm_used": f"{p.request_count_minute}/{p.rpm_limit}",
                "rpd_used": f"{p.request_count_day}/{p.rpd_limit}",
                "priority": p.priority,
            }
            for p in self.providers
        ]


class LLMProviderError(Exception):
    """Raised when all LLM providers fail."""
    pass
```

### Project Structure

```
langgraph-ai-chatbot/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                 # FastAPI app entry point
│   │   ├── config.py               # Settings and environment vars
│   │   ├── graph/
│   │   │   ├── __init__.py
│   │   │   ├── state.py            # ChatState TypedDict definition
│   │   │   ├── builder.py          # Graph construction (build_chatbot_graph)
│   │   │   ├── routing.py          # Routing functions
│   │   │   └── nodes/
│   │   │       ├── __init__.py
│   │   │       ├── intent_classifier.py
│   │   │       ├── clarification_agent.py
│   │   │       ├── data_validator.py
│   │   │       ├── executor.py
│   │   │       ├── proactive_suggestion.py
│   │   │       ├── persona_tone_adapter.py
│   │   │       └── audit_log.py
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── routes.py           # FastAPI routes
│   │   │   ├── schemas.py          # Request/Response Pydantic models
│   │   │   └── middleware.py       # Auth, rate limiting, CORS
│   │   ├── memory/
│   │   │   ├── __init__.py
│   │   │   ├── redis_store.py      # Redis session management
│   │   │   ├── vector_store.py     # Chroma/Qdrant operations
│   │   │   └── manager.py          # MemoryManager class
│   │   ├── llm/
│   │   │   ├── __init__.py
│   │   │   ├── provider_rotator.py  # LLMProviderRotator + FREE_PROVIDERS config
│   │   │   ├── provider_config.py   # ProviderConfig dataclass + ProviderStatus enum
│   │   │   └── prompts.py          # System prompts and templates
│   │   └── tools/
│   │       ├── __init__.py
│   │       ├── registry.py         # TOOL_REGISTRY
│   │       ├── web_search.py
│   │       ├── code_interpreter.py
│   │       ├── diagram_generator.py
│   │       └── knowledge_retrieval.py
│   ├── tests/
│   │   ├── unit/
│   │   │   ├── test_intent_classifier.py
│   │   │   ├── test_routing.py
│   │   │   ├── test_executor.py
│   │   │   └── test_tone_adapter.py
│   │   ├── integration/
│   │   │   ├── test_graph_flow.py
│   │   │   ├── test_streaming.py
│   │   │   └── test_memory.py
│   │   └── property/
│   │       ├── test_confidence_routing.py
│   │       ├── test_audit_completeness.py
│   │       └── test_streaming_consistency.py
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── components/
│   │   │   ├── ChatWindow.tsx
│   │   │   ├── MessageBubble.tsx
│   │   │   ├── SuggestionChips.tsx
│   │   │   ├── ReasoningPanel.tsx
│   │   │   ├── StreamingIndicator.tsx
│   │   │   └── ConfidenceBar.tsx
│   │   ├── hooks/
│   │   │   ├── useChatStream.ts
│   │   │   └── useAuditLog.ts
│   │   ├── types/
│   │   │   └── index.ts
│   │   └── utils/
│   │       └── sse.ts
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
├── docker-compose.yml              # Redis, Chroma, PostgreSQL, App
└── README.md
```
