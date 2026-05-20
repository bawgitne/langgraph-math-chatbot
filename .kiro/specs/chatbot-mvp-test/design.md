# Design Document: LangGraph AI Chatbot MVP Test

## Overview

This system is a simplified, stateless AI chatbot MVP built on LangGraph to validate the core pipeline before adding persistence and adaptive features. It processes text-only input through a minimal graph: IntentClassifier → ClarificationAgent OR Executor → Response.

The MVP strips away Redis, Vector Store, PostgreSQL, user profiles, and conversation history. Each request is independent. The clarification flow is handled within a single request-response lifecycle using in-memory state. The system uses free LLM API rotation across 6 providers (Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, Mistral) with round-robin selection and automatic rate-limit failover.

**Key Design Decisions:**
- **Stateless**: No persistence between requests. Clarification state lives only in-memory during a single request lifecycle.
- **Simplified Graph**: Only 3 core nodes (IntentClassifier, ClarificationAgent, Executor) — no DataValidator, ProactiveSuggestion, PersonaToneAdapter, or AuditLog nodes.
- **Synchronous Response**: No SSE streaming. Request-response pattern only.
- **Free LLM Only**: Round-robin rotation across free providers with 60-second cooldown on rate-limited providers.

## Architecture

### System-Level Architecture

```mermaid
graph TD
    subgraph Frontend["Frontend (React)"]
        UI[Chat UI]
        MERMAID[Mermaid.js Renderer]
        CODE[Code Block Display]
    end

    subgraph Backend["Backend (FastAPI + Python)"]
        API[FastAPI Gateway]
        VAL[Input Validator]
        RATE[Rate Limiter - per IP]
    end

    subgraph LangGraph["LangGraph Pipeline"]
        IC[IntentClassifier Node]
        CA[ClarificationAgent Node]
        EX[Executor Node]
    end

    subgraph Tools["Execution Tools"]
        MR[Mermaid Renderer]
        MA[Manim Renderer]
        GR[General Response]
    end

    subgraph LLM["LLM Provider Pool"]
        ROT[ProviderRotator - Round Robin]
        GROQ[Groq]
        CEREBRAS[Cerebras]
        GAS[Google AI Studio]
        OR[OpenRouter]
        GH[GitHub Models]
        MISTRAL[Mistral]
    end

    UI --> API
    API --> VAL
    VAL --> IC
    IC -->|confidence >= 0.7| EX
    IC -->|confidence < 0.7| CA
    CA -->|clarification_count < 3| IC
    CA -->|clarification_count >= 3| EX
    EX --> MR
    EX --> MA
    EX --> GR
    EX --> API
    API --> UI

    IC --> ROT
    CA --> ROT
    EX --> ROT
    ROT --> GROQ
    ROT --> CEREBRAS
    ROT --> GAS
    ROT --> OR
    ROT --> GH
    ROT --> MISTRAL
```

### Request Flow Sequence

```mermaid
sequenceDiagram
    participant User
    participant Frontend as React Chat UI
    participant API as FastAPI Gateway
    participant Graph as LangGraph Engine
    participant IC as IntentClassifier
    participant CA as ClarificationAgent
    participant EX as Executor
    participant LLM as LLM Provider Pool

    User->>Frontend: Type message + Send
    Frontend->>API: POST /api/chat {message}
    API->>API: Validate input (length, type, rate limit)
    API->>Graph: invoke(state)
    Graph->>IC: classify_intent(message)
    IC->>LLM: Classify intent + confidence
    LLM-->>IC: {intent, confidence, top_intents}

    alt confidence >= 0.7
        IC->>EX: execute(intent, message)
        alt intent == draw_diagram
            EX->>LLM: Generate Mermaid code
            LLM-->>EX: Mermaid.js code
        else intent == generate_animation
            EX->>LLM: Generate Manim code
            LLM-->>EX: Python Manim code
        else intent == general_response
            EX->>LLM: Generate text response
            LLM-->>EX: Text response
        end
        EX-->>API: {response, intent, confidence, diagram_code?, manim_code?}
    else confidence < 0.7
        IC->>CA: ambiguous_intent(top_intents)
        CA->>LLM: Generate clarification question
        LLM-->>CA: Clarification question
        
        loop clarification_count < 3
            CA-->>API: Return clarification question
            API-->>Frontend: {response: clarification_question}
            Frontend-->>User: Display clarification
            User->>Frontend: Respond to clarification
            Frontend->>API: POST /api/chat {message: combined}
            API->>Graph: invoke(state with history)
            Graph->>IC: re-classify(combined message)
            IC->>LLM: Re-classify
            LLM-->>IC: {intent, confidence}
            alt confidence >= 0.7
                IC->>EX: execute(intent)
                EX-->>API: Final response
            else still ambiguous
                IC->>CA: still ambiguous
            end
        end
        
        Note over CA: After 3 attempts, force-route to Executor
        CA->>EX: force_execute(highest_scored_intent)
        EX-->>API: Best-effort response
    end

    API-->>Frontend: JSON response
    Frontend-->>User: Display response/diagram/code
```

### Confidence-Based Routing Flow

```mermaid
flowchart TD
    START([User Message Received]) --> CLASSIFY[IntentClassifier]
    CLASSIFY --> CHECK{confidence >= 0.7?}
    
    CHECK -->|Yes| EXECUTE[Executor]
    CHECK -->|No| CLARIFY_CHECK{clarification_count >= 3?}
    
    CLARIFY_CHECK -->|No| CLARIFY[ClarificationAgent]
    CLARIFY_CHECK -->|Yes| FORCE[Force Execute with Best Intent]
    
    CLARIFY --> RECLASSIFY[Re-classify with Combined Input]
    RECLASSIFY --> CHECK
    
    EXECUTE --> ROUTE_TOOL{Intent Type?}
    FORCE --> ROUTE_TOOL
    
    ROUTE_TOOL -->|draw_diagram| MERMAID[Mermaid Renderer]
    ROUTE_TOOL -->|generate_animation| MANIM[Manim Renderer]
    ROUTE_TOOL -->|general_response| GENERAL[General Response]
    
    MERMAID --> RESPOND([Return Response])
    MANIM --> RESPOND
    GENERAL --> RESPOND
```

## Components and Interfaces

### Component 1: IntentClassifier Node

**Purpose**: Classifies user input into one of three supported intents with a confidence score. Routes to ClarificationAgent when confidence is below 0.7 threshold.

**Interface**:
```python
from pydantic import BaseModel, Field
from typing import Literal

SUPPORTED_INTENTS = ["draw_diagram", "generate_animation", "general_response"]

class ScoredIntent(BaseModel):
    intent: str
    confidence: float = Field(ge=0.0, le=1.0)

class IntentClassification(BaseModel):
    """Structured output for intent classification."""
    intent: Literal["draw_diagram", "generate_animation", "general_response"]
    confidence: float = Field(ge=0.0, le=1.0)
    top_intents: list[ScoredIntent] = Field(min_length=1, max_length=3)
    reasoning: str


async def intent_classifier_node(state: ChatState) -> ChatState:
    """
    Classify user message into intent with confidence scoring.
    
    Preconditions:
        - state["message"] is a non-empty string
        - LLM provider is available via ProviderRotator
    
    Postconditions:
        - state["current_intent"] is one of SUPPORTED_INTENTS
        - state["intent_confidence"] is in [0.0, 1.0]
        - state["top_intents"] contains top-3 scored intents
    
    Algorithm:
        1. Extract user message from state
        2. Build classification prompt with supported intents
        3. Call LLM via ProviderRotator with structured output
        4. Parse and validate response
        5. Return updated state with intent and confidence
    """
    ...
```

**Responsibilities**:
- Classify user message into exactly one of: `draw_diagram`, `generate_animation`, `general_response`
- Return confidence score between 0.0 and 1.0
- Return top-3 scored intents for routing transparency
- Use ProviderRotator for LLM calls

---

### Component 2: ClarificationAgent Node

**Purpose**: Generates targeted clarification questions when intent confidence is below 0.7. Tracks clarification attempts and forces execution after 3 attempts.

**Interface**:
```python
class ClarificationResult(BaseModel):
    question: str
    top_candidates: list[ScoredIntent]
    missing_fields: list[str] | None = None
    clarification_count: int


async def clarification_agent_node(state: ChatState) -> ChatState:
    """
    Generate clarification question or force-route after max attempts.
    
    Preconditions:
        - state["intent_confidence"] < 0.7
        - state["clarification_count"] < 3 (otherwise should not be called)
        - state["top_intents"] is populated
    
    Postconditions:
        - state["clarification_count"] incremented by 1
        - state["response"] contains clarification question
        - OR state routes to Executor if max attempts reached
    
    Algorithm:
        1. Increment clarification_count
        2. If clarification_count >= 3: force-route to Executor with highest-scored intent
        3. Otherwise: generate clarification question presenting top intent candidates
        4. Return updated state
    """
    ...
```

**Responsibilities**:
- Generate natural-language clarification questions presenting top intent candidates
- Ask for missing information when required data fields are absent
- Track clarification attempts (increment `clarification_count`)
- Force-route to Executor after 3 failed clarification attempts
- Combine original message with clarification response for re-classification

---

### Component 3: Executor Node

**Purpose**: Dispatches validated intents to the appropriate tool (Mermaid Renderer, Manim Renderer, or General Response generator).

**Interface**:
```python
class ExecutionResult(BaseModel):
    response: str
    intent: str
    confidence: float
    diagram_code: str | None = None
    manim_code: str | None = None
    error: str | None = None


async def executor_node(state: ChatState) -> ChatState:
    """
    Execute the classified intent using the appropriate tool.
    
    Preconditions:
        - state["current_intent"] is one of SUPPORTED_INTENTS
        - state["intent_confidence"] >= 0.7 OR state["clarification_count"] >= 3
        - state["message"] is a non-empty string
    
    Postconditions:
        - state["response"] contains the execution result
        - state["diagram_code"] is set if intent is draw_diagram
        - state["manim_code"] is set if intent is generate_animation
        - state["error"] is set if execution failed
    
    Algorithm:
        1. Route to appropriate tool based on current_intent
        2. Call tool via LLM ProviderRotator
        3. Validate output (Mermaid syntax, Python syntax)
        4. Return result or error
    """
    ...
```

**Responsibilities**:
- Route to Mermaid Renderer for `draw_diagram` intent
- Route to Manim Renderer for `generate_animation` intent
- Route to General Response for `general_response` intent
- Validate generated code (Mermaid syntax, Python AST)
- Handle tool failures with descriptive error messages
- Enforce 30-second timeout on LLM calls

---

### Component 4: LLM Provider Rotator

**Purpose**: Manages round-robin rotation across free LLM providers with rate-limit detection and automatic failover.

**Interface**:
```python
from dataclasses import dataclass, field
from datetime import datetime
import time

@dataclass
class ProviderStatus:
    name: str
    api_key_env: str
    base_url: str
    model: str
    is_available: bool = True
    rate_limited_until: float = 0.0  # Unix timestamp
    requests_this_minute: int = 0
    requests_today: int = 0
    minute_limit: int = 30
    daily_limit: int = 1500
    last_request_time: float = 0.0


class LLMProviderRotator:
    """
    Round-robin LLM provider rotation with rate-limit handling.
    
    Preconditions:
        - At least one provider has a valid API key in environment
    
    Postconditions:
        - Returns LLM response from an available provider
        - Rate-limited providers are skipped with 60s cooldown
        - Raises AllProvidersUnavailableError if none available
    """
    
    def __init__(self):
        self.providers: list[ProviderStatus] = [...]
        self.current_index: int = 0
    
    async def invoke(self, messages: list, **kwargs) -> str:
        """
        Call the next available LLM provider.
        
        Algorithm:
            1. Start from current_index
            2. Check if provider is available (not rate-limited, within limits)
            3. If available: make request, advance index, return response
            4. If HTTP 429: mark rate-limited for 60s, try next
            5. If all providers exhausted: raise AllProvidersUnavailableError
        """
        ...
    
    async def invoke_structured(self, messages: list, schema: type[BaseModel]) -> BaseModel:
        """Call LLM with structured output parsing."""
        ...
    
    def get_next_available_provider(self) -> ProviderStatus | None:
        """Find next provider that is not rate-limited."""
        ...
    
    def mark_rate_limited(self, provider: ProviderStatus) -> None:
        """Mark provider as rate-limited with 60s cooldown."""
        ...
    
    def get_health_status(self) -> dict:
        """Return provider availability without exposing API keys."""
        ...


class AllProvidersUnavailableError(Exception):
    """Raised when all LLM providers are rate-limited or unavailable."""
    estimated_retry_seconds: int
```

**Responsibilities**:
- Maintain ordered list of 6 providers with their status
- Round-robin selection of next available provider
- Track per-provider request counts (per-minute, per-day)
- Mark providers as rate-limited for 60 seconds on HTTP 429
- Skip providers that have exceeded known limits
- Expose health-check data without API keys
- Raise clear error when all providers are unavailable

---

### Component 5: Mermaid Renderer Tool

**Purpose**: Generates syntactically valid Mermaid.js diagram code from user requests.

**Interface**:
```python
class MermaidResult(BaseModel):
    code: str
    diagram_type: Literal["flowchart", "sequence", "classDiagram"]
    is_valid: bool
    error: str | None = None


async def mermaid_renderer(message: str, diagram_type: str | None, rotator: LLMProviderRotator) -> MermaidResult:
    """
    Generate Mermaid.js diagram code.
    
    Preconditions:
        - message describes what to diagram
        - rotator has at least one available provider
    
    Postconditions:
        - Returns syntactically valid Mermaid.js code
        - diagram_type matches requested type (or auto-detected)
        - is_valid is True if code parses correctly
    
    Algorithm:
        1. Determine diagram type (from user request or auto-detect)
        2. Build prompt with Mermaid.js syntax rules for that type
        3. Call LLM to generate diagram code
        4. Validate syntax (basic structural checks)
        5. Return result with validation status
    """
    ...
```

---

### Component 6: Manim Renderer Tool

**Purpose**: Generates syntactically valid Python Manim animation code.

**Interface**:
```python
class ManimResult(BaseModel):
    code: str
    is_valid_syntax: bool
    error: str | None = None


async def manim_renderer(message: str, rotator: LLMProviderRotator) -> ManimResult:
    """
    Generate Python Manim animation code.
    
    Preconditions:
        - message describes the animation to create
        - rotator has at least one available provider
    
    Postconditions:
        - Returns Python code that passes ast.parse()
        - Code imports only from manim and Python standard library
        - is_valid_syntax is True if ast.parse succeeds
    
    Algorithm:
        1. Build prompt with Manim library constraints
        2. Call LLM to generate Manim code
        3. Validate with ast.parse()
        4. Check imports are only from manim + stdlib
        5. Return result with validation status
    """
    ...
```

---

### Component 7: FastAPI Gateway

**Purpose**: HTTP interface between React frontend and LangGraph pipeline. Handles input validation, rate limiting, and CORS.

**Interface**:
```python
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

class ChatResponse(BaseModel):
    response: str
    intent: str
    confidence: float
    diagram_code: str | None = None
    manim_code: str | None = None

class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None


app = FastAPI()

@app.post("/api/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest, req: Request) -> ChatResponse:
    """
    Main chat endpoint.
    
    Preconditions:
        - request.message is 1-2000 characters
        - Content-Type is application/json
        - Client IP has not exceeded rate limit
    
    Postconditions:
        - Returns ChatResponse with intent, confidence, and content
        - Returns HTTP 400 for invalid input
        - Returns HTTP 429 for rate-limited clients
        - Returns HTTP 500 for unhandled errors (no internal details)
    """
    ...

@app.get("/api/health")
async def health_check() -> dict:
    """Return provider availability status."""
    ...
```

**Responsibilities**:
- Expose POST `/api/chat` endpoint
- Validate input (length, type, no binary/file uploads)
- Enforce per-IP rate limiting (20 req/min)
- Sanitize input before LLM prompt inclusion
- Configure CORS for allowed frontend origins
- Log request metadata to stdout (timestamp, intent, confidence, provider, duration)
- Return generic error messages on unhandled exceptions

---

### Component 8: React Chat UI

**Purpose**: Simple chat interface for sending messages and displaying responses including rendered diagrams and code blocks.

**Interface**:
```typescript
// Types
interface ChatMessage {
  id: string;
  role: 'user' | 'bot';
  content: string;
  intent?: string;
  confidence?: number;
  diagramCode?: string;
  manimCode?: string;
  timestamp: Date;
  isError?: boolean;
}

interface ChatState {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
}

// Components
function ChatApp(): JSX.Element;          // Root chat component
function MessageList(): JSX.Element;      // Scrollable message list
function MessageBubble(props: { message: ChatMessage }): JSX.Element;  // Individual message
function MermaidDiagram(props: { code: string }): JSX.Element;         // Mermaid renderer
function CodeBlock(props: { code: string; language: string }): JSX.Element;  // Syntax-highlighted code
function ChatInput(): JSX.Element;        // Input field + send button
function LoadingIndicator(): JSX.Element; // Loading state display

// API Service
async function sendMessage(message: string): Promise<ChatResponse>;
```

**Responsibilities**:
- Display message input field and send button
- Show user/bot messages in distinct chat bubbles
- Render Mermaid diagrams inline when `diagram_code` is present
- Display Manim code in syntax-highlighted blocks with copy button
- Show loading indicator while waiting for response
- Display user-friendly error messages on API errors

## Data Models

### ChatState (LangGraph State)

```python
from typing import TypedDict

class ChatState(TypedDict):
    # Input
    message: str                    # Current user message
    combined_message: str           # Original + clarification responses combined
    
    # Intent classification
    current_intent: str | None      # "draw_diagram" | "generate_animation" | "general_response"
    intent_confidence: float        # 0.0 - 1.0
    top_intents: list[dict]         # [{intent: str, confidence: float}] top-3
    
    # Clarification tracking (in-memory only, single request lifecycle)
    clarification_count: int        # 0-3, incremented per clarification attempt
    clarification_history: list[str]  # Previous clarification Q&A within this request
    
    # Execution result
    response: str | None            # Final text response
    diagram_code: str | None        # Mermaid.js code (if draw_diagram)
    manim_code: str | None          # Python Manim code (if generate_animation)
    error: str | None               # Error message if execution failed
    
    # Routing control
    route_decision: str             # "classify" | "clarify" | "execute" | "end"
    
    # Metadata (logged to stdout, not persisted)
    provider_used: str | None       # Which LLM provider handled this request
    duration_ms: int                # Total processing time
```

**Validation Rules**:
- `intent_confidence` must be between 0.0 and 1.0
- `clarification_count` must be between 0 and 3
- `current_intent` must be one of `SUPPORTED_INTENTS` or None
- `message` must be 1-2000 characters (enforced at API layer)

---

### API Request/Response Models

```python
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    """Incoming chat request."""
    message: str = Field(
        min_length=1, 
        max_length=2000,
        description="User text message"
    )

class ChatResponse(BaseModel):
    """Outgoing chat response."""
    response: str = Field(description="Bot response text")
    intent: str = Field(description="Classified intent")
    confidence: float = Field(ge=0.0, le=1.0, description="Intent confidence score")
    diagram_code: str | None = Field(default=None, description="Mermaid.js code if diagram was generated")
    manim_code: str | None = Field(default=None, description="Python Manim code if animation was generated")

class ErrorResponse(BaseModel):
    """Error response."""
    error: str = Field(description="Error message")
    detail: str | None = Field(default=None, description="Additional detail")
```

---

### Provider Configuration Model

```python
from dataclasses import dataclass

@dataclass
class ProviderConfig:
    """Configuration for a single LLM provider."""
    name: str                   # "groq", "cerebras", etc.
    api_key_env: str            # Environment variable name for API key
    base_url: str               # API base URL
    model: str                  # Model identifier
    rpm_limit: int              # Requests per minute limit
    rpd_limit: int              # Requests per day limit
    supports_structured: bool   # Whether provider supports structured output

PROVIDER_CONFIGS = [
    ProviderConfig(
        name="groq",
        api_key_env="GROQ_API_KEY",
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.3-70b-versatile",
        rpm_limit=30,
        rpd_limit=14400,
        supports_structured=True,
    ),
    ProviderConfig(
        name="cerebras",
        api_key_env="CEREBRAS_API_KEY",
        base_url="https://api.cerebras.ai/v1",
        model="llama-3.3-70b",
        rpm_limit=30,
        rpd_limit=1000,
        supports_structured=True,
    ),
    ProviderConfig(
        name="google_ai_studio",
        api_key_env="GOOGLE_AI_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        model="gemini-2.0-flash",
        rpm_limit=15,
        rpd_limit=1500,
        supports_structured=True,
    ),
    ProviderConfig(
        name="openrouter",
        api_key_env="OPENROUTER_API_KEY",
        base_url="https://openrouter.ai/api/v1",
        model="meta-llama/llama-3.3-70b-instruct:free",
        rpm_limit=20,
        rpd_limit=200,
        supports_structured=False,
    ),
    ProviderConfig(
        name="github_models",
        api_key_env="GITHUB_TOKEN",
        base_url="https://models.inference.ai.azure.com",
        model="gpt-4o-mini",
        rpm_limit=15,
        rpd_limit=150,
        supports_structured=True,
    ),
    ProviderConfig(
        name="mistral",
        api_key_env="MISTRAL_API_KEY",
        base_url="https://api.mistral.ai/v1",
        model="mistral-small-latest",
        rpm_limit=30,
        rpd_limit=2000,
        supports_structured=True,
    ),
]
```

---

### Rate Limiter Model

```python
from dataclasses import dataclass, field
from collections import defaultdict
import time

@dataclass
class RateLimitEntry:
    """Per-IP rate limit tracking."""
    request_timestamps: list[float] = field(default_factory=list)
    
    def is_rate_limited(self, max_requests: int = 20, window_seconds: int = 60) -> bool:
        """Check if IP has exceeded rate limit."""
        now = time.time()
        # Remove timestamps outside the window
        self.request_timestamps = [
            ts for ts in self.request_timestamps 
            if now - ts < window_seconds
        ]
        return len(self.request_timestamps) >= max_requests
    
    def record_request(self) -> None:
        """Record a new request timestamp."""
        self.request_timestamps.append(time.time())
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: IntentClassifier Output Validity

*For any* non-empty user message, the IntentClassifier SHALL return exactly one intent from the set {draw_diagram, generate_animation, general_response}, a confidence score in [0.0, 1.0], and a top_intents list of 1-3 entries where each entry has a valid intent and confidence in [0.0, 1.0].

**Validates: Requirements 1.1, 1.2**

### Property 2: Confidence Routing Invariant

*For any* ChatState, the routing function SHALL route to "execute" when intent_confidence >= 0.7, route to "clarify" when intent_confidence < 0.7 AND clarification_count < 3, and force-route to "execute" when clarification_count >= 3 regardless of confidence value.

**Validates: Requirements 1.3, 1.4, 2.4**

### Property 3: Clarification Count Monotonic Increment

*For any* invocation of the ClarificationAgent, the clarification_count in the output state SHALL equal the input state's clarification_count plus exactly 1, and the output clarification_count SHALL never exceed 3.

**Validates: Requirements 2.5**

### Property 4: Mermaid Diagram Type Matching

*For any* diagram generation request that specifies a diagram type from {flowchart, sequence, classDiagram}, the generated Mermaid.js code SHALL begin with the corresponding Mermaid diagram type keyword.

**Validates: Requirements 3.4**

### Property 5: Manim Code Validity

*For any* generated Manim animation code, the output SHALL pass Python syntax validation (ast.parse) and all import statements SHALL reference only the manim library or Python standard library modules.

**Validates: Requirements 4.1, 4.2, 4.3**

### Property 6: Provider Round-Robin with Rate-Limit Skipping

*For any* sequence of LLM calls, the ProviderRotator SHALL select providers in round-robin order, skipping any provider whose rate_limited_until timestamp is in the future or whose request count has exceeded its known RPM/RPD limits.

**Validates: Requirements 6.2, 6.3, 6.4**

### Property 7: Request Independence (Statelessness)

*For any* two sequential requests to the API, the response to the second request SHALL be identical regardless of what the first request contained, given the same LLM provider behavior.

**Validates: Requirements 7.1**

### Property 8: Response Structure Completeness

*For any* successful chat request, the response JSON SHALL contain all required fields: response (string), intent (string), confidence (float in [0.0, 1.0]), diagram_code (string or null), and manim_code (string or null).

**Validates: Requirements 8.3**

### Property 9: Input Validation Without Echo

*For any* request that fails input validation (message > 2000 chars, non-text content, or malformed JSON), the API SHALL return HTTP 400 with a descriptive error message that does NOT contain the original invalid input content.

**Validates: Requirements 8.2, 8.4, 10.2, 10.5**

### Property 10: Prompt Injection Sanitization

*For any* user message containing known prompt injection patterns (e.g., "ignore previous instructions", system prompt overrides, delimiter escapes), the sanitized message passed to the LLM SHALL not contain the raw injection payload.

**Validates: Requirements 10.1**

### Property 11: Per-IP Rate Limiting

*For any* single IP address, after sending 20 requests within a 60-second window, subsequent requests SHALL receive HTTP 429 responses until the window expires.

**Validates: Requirements 10.3**


## Error Handling

### Error Scenario 1: LLM Provider Rate Limit (HTTP 429)

**Condition**: Current provider returns HTTP 429 (rate limit exceeded).
**Response**: Mark provider as rate-limited with 60-second cooldown. Immediately try next provider in rotation.
**Recovery**: Provider automatically becomes available after 60-second cooldown expires. If all providers are rate-limited, return graceful error with estimated retry time.

### Error Scenario 2: All Providers Unavailable

**Condition**: All 6 LLM providers are rate-limited or returning errors.
**Response**: Return HTTP 503 with message: "All AI providers are temporarily unavailable. Please retry in {estimated_seconds} seconds."
**Recovery**: Providers recover automatically as cooldown timers expire. Health endpoint shows current status.

### Error Scenario 3: LLM Provider Timeout

**Condition**: LLM provider does not respond within 30 seconds.
**Response**: Cancel request, try next available provider. If retry also fails, return timeout error to user.
**Recovery**: Log timeout event. Provider remains in rotation (timeouts don't trigger rate-limit cooldown).

### Error Scenario 4: Clarification Deadlock

**Condition**: User provides unclear input 3 times in a row (clarification_count reaches 3 without confidence >= 0.7).
**Response**: Force-route to Executor with highest-scored intent. Include disclaimer in response that the system made its best guess.
**Recovery**: No recovery needed — stateless system. Next request starts fresh.

### Error Scenario 5: Mermaid Syntax Generation Failure

**Condition**: LLM generates invalid Mermaid.js syntax that fails validation.
**Response**: Return error message describing the syntax failure. Include the attempted code for user inspection.
**Recovery**: User can rephrase their diagram request. No state to clean up.

### Error Scenario 6: Manim Code Generation Failure

**Condition**: Generated Python code fails ast.parse() or contains disallowed imports.
**Response**: Return error with details (syntax error location or disallowed import name). Include generated code for inspection.
**Recovery**: User can rephrase their animation request.

### Error Scenario 7: Invalid Input

**Condition**: Request body is malformed, message exceeds 2000 chars, or content-type is not application/json.
**Response**: Return HTTP 400 with descriptive error (e.g., "Message exceeds maximum length of 2000 characters"). Never echo back the invalid input.
**Recovery**: User corrects input and resubmits.

### Error Scenario 8: Unhandled Exception

**Condition**: Unexpected error occurs during request processing.
**Response**: Return HTTP 500 with generic message: "An internal error occurred. Please try again." No stack traces or internal details exposed.
**Recovery**: Error logged to stdout with full traceback for debugging. System continues serving other requests.

### Error Scenario 9: Rate Limit Exceeded (Per-IP)

**Condition**: Single IP exceeds 20 requests per minute.
**Response**: Return HTTP 429 with message: "Rate limit exceeded. Please wait before sending more requests."
**Recovery**: Automatic — rate limit window expires after 60 seconds.


## Testing Strategy

### Unit Testing Approach

**Framework**: pytest + pytest-asyncio (Python backend), Vitest + React Testing Library (frontend)

**Backend Unit Tests**:
- IntentClassifier routing logic with boundary values (0.69, 0.70, 0.71)
- ClarificationAgent count tracking and force-route behavior
- ProviderRotator round-robin selection and rate-limit marking
- Input validation (length, type, sanitization)
- Rate limiter per-IP tracking
- Mermaid syntax validation (basic structural checks)
- Manim code validation (ast.parse, import checking)

**Frontend Unit Tests**:
- ChatInput component renders input field and send button
- MessageBubble renders user vs bot messages differently
- MermaidDiagram component triggers Mermaid rendering
- CodeBlock component shows syntax highlighting and copy button
- Loading indicator appears during API calls
- Error messages display on API failure

### Property-Based Testing Approach

**Property Test Library**: Hypothesis (Python)

Property-based testing is appropriate for this feature because the core pipeline contains pure functions with clear input/output behavior (routing logic, validation, provider rotation) and universal properties that hold across a wide input space.

**Configuration**: Each property test runs minimum 100 iterations.

**Properties to implement**:

| Property | Tag | Description |
|----------|-----|-------------|
| 1 | Feature: chatbot-mvp-test, Property 1: IntentClassifier output validity | For any message, output has valid intent, confidence in [0,1], and top-3 list |
| 2 | Feature: chatbot-mvp-test, Property 2: Confidence routing invariant | Routing decision is deterministic based on confidence and clarification_count |
| 3 | Feature: chatbot-mvp-test, Property 3: Clarification count increment | Each clarification invocation increments count by exactly 1 |
| 4 | Feature: chatbot-mvp-test, Property 4: Mermaid diagram type matching | Requested diagram type matches output code keyword |
| 5 | Feature: chatbot-mvp-test, Property 5: Manim code validity | Generated code passes ast.parse and has valid imports |
| 6 | Feature: chatbot-mvp-test, Property 6: Provider round-robin with rate-limit skipping | Providers selected in order, rate-limited ones skipped |
| 7 | Feature: chatbot-mvp-test, Property 7: Request independence | Sequential requests produce independent results |
| 8 | Feature: chatbot-mvp-test, Property 8: Response structure completeness | All required fields present with correct types |
| 9 | Feature: chatbot-mvp-test, Property 9: Input validation without echo | Invalid input returns 400 without echoing input |
| 10 | Feature: chatbot-mvp-test, Property 10: Prompt injection sanitization | Injection patterns are removed/escaped before LLM |
| 11 | Feature: chatbot-mvp-test, Property 11: Per-IP rate limiting | 21st request in 60s window returns 429 |

### Integration Testing Approach

- End-to-end flow: message → intent classification → execution → response
- Clarification flow: low confidence → clarification → re-classification → execution
- Provider failover: mock 429 from first provider, verify second is used
- Mermaid generation: verify output renders without errors
- Manim generation: verify output passes ast.parse
- CORS: verify only allowed origins get responses
- Rate limiting: verify 429 after limit exceeded

### Test Environment

- Backend: pytest with httpx.AsyncClient for FastAPI testing
- Frontend: Vitest with jsdom environment
- LLM calls: Mocked with deterministic responses for unit/property tests
- Integration tests: Use real providers with low iteration counts

## Dependencies

| Dependency | Version | Purpose |
|-----------|---------|---------|
| langgraph | >=0.2.0 | State machine orchestration |
| langchain-openai | >=0.1.0 | OpenAI-compatible API calls (Groq, Cerebras, OpenRouter, GitHub Models) |
| langchain-google-genai | >=2.0.0 | Google AI Studio (Gemini) integration |
| langchain-mistralai | >=0.2.0 | Mistral integration |
| fastapi | >=0.110.0 | HTTP API gateway |
| uvicorn | >=0.27.0 | ASGI server |
| pydantic | >=2.0.0 | Data validation and models |
| httpx | >=0.27.0 | Async HTTP client for LLM providers |
| python-dotenv | >=1.0.0 | Environment variable loading |
| pytest | >=8.0.0 | Testing framework |
| pytest-asyncio | >=0.23.0 | Async test support |
| hypothesis | >=6.0.0 | Property-based testing |
| react | >=18.0.0 | Frontend UI framework |
| mermaid | >=10.0.0 | Diagram rendering in frontend |
| react-syntax-highlighter | >=15.0.0 | Code block syntax highlighting |

