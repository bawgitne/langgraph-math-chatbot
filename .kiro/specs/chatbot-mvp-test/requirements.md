# Requirements Document

## Introduction

This document defines the requirements for the LangGraph AI Chatbot MVP Test — a simplified, stateless version of the full LangGraph AI Chatbot system. The purpose of this MVP is to validate that the core LangGraph pipeline works correctly before adding memory, persistence, and adaptive features.

**Key MVP constraints:**
- No conversation history or context between messages (stateless per request)
- No Redis, Vector Store, or PostgreSQL dependencies
- No user profiles or adaptive learning
- Simplified graph: IntentClassifier → ClarificationAgent OR Executor → Response

**Tech Stack:** Python (LangGraph + FastAPI) backend, React frontend (simple chat UI), Free LLM API rotation (Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, Mistral).

## Glossary

- **LangGraph**: Python framework for building stateful, multi-actor applications with LLMs using graph-based state machines.
- **Intent_Classifier**: The LangGraph node responsible for classifying user message intent and producing a confidence score.
- **Clarification_Agent**: The LangGraph node that generates follow-up questions when intent is ambiguous or required data is missing.
- **Executor**: The LangGraph node that dispatches validated intents to the appropriate tool (diagram generation, Manim animation, or general response).
- **Confidence_Score**: A float value between 0.0 and 1.0 indicating how certain the Intent_Classifier is about its classification.
- **Mermaid_Renderer**: The tool that generates diagrams using Mermaid.js syntax.
- **Manim_Renderer**: The tool that generates and renders Python Manim animation code.
- **LLM_Provider_Pool**: The collection of free LLM API providers used in round-robin rotation.
- **API_Gateway**: The FastAPI layer that receives user requests and returns responses.
- **Chat_UI**: The React-based frontend providing a simple chat interface.

## Requirements

### Requirement 1: Intent Classification with Confidence Scoring

**User Story:** As a user, I want the chatbot to correctly identify what I'm asking for, so that it can route my request to the right tool or ask for clarification.

#### Acceptance Criteria

1. WHEN a user text message is received, THE Intent_Classifier SHALL return exactly one intent from the supported set (draw_diagram, generate_animation, general_response) and a Confidence_Score between 0.0 and 1.0.
2. WHEN a user text message is received, THE Intent_Classifier SHALL return the top-3 scored intents for routing transparency.
3. WHEN the Confidence_Score is greater than or equal to 0.7, THE Intent_Classifier SHALL route the request directly to the Executor.
4. WHEN the Confidence_Score is less than 0.7, THE Intent_Classifier SHALL route the request to the Clarification_Agent.

### Requirement 2: Clarification Flow

**User Story:** As a user, I want the chatbot to ask me follow-up questions when my request is unclear, so that it can provide an accurate response.

#### Acceptance Criteria

1. WHEN the intent is ambiguous (Confidence_Score less than 0.7), THE Clarification_Agent SHALL generate a natural-language question presenting the top intent candidates to the user.
2. WHEN required data fields for the classified intent are missing, THE Clarification_Agent SHALL ask specifically for the missing information.
3. WHEN the user responds to a clarification question, THE Intent_Classifier SHALL re-classify the combined original message and clarification response.
4. IF clarification_count reaches 3 without achieving Confidence_Score greater than or equal to 0.7, THEN THE Clarification_Agent SHALL force-route to the Executor with the highest-scored intent.
5. THE Clarification_Agent SHALL increment clarification_count by 1 on each invocation within a single request lifecycle.

### Requirement 3: Mermaid Diagram Generation

**User Story:** As a user, I want to request diagrams and receive valid Mermaid.js code, so that I can visualize concepts, flows, and architectures.

#### Acceptance Criteria

1. WHEN the Executor receives an intent of type draw_diagram, THE Mermaid_Renderer SHALL generate syntactically valid Mermaid.js code.
2. WHEN the Mermaid_Renderer produces output, THE Mermaid_Renderer SHALL return code that parses without errors using the Mermaid.js parser.
3. THE Mermaid_Renderer SHALL support at minimum: flowchart, sequence diagram, and class diagram types.
4. WHEN the user specifies a diagram type, THE Mermaid_Renderer SHALL generate code matching the requested diagram type.
5. IF the Mermaid_Renderer fails to generate valid syntax, THEN THE Executor SHALL return an error message describing the failure.

### Requirement 4: Manim Animation Generation

**User Story:** As a user, I want to request animations and receive executable Manim Python code, so that I can visualize mathematical or conceptual animations.

#### Acceptance Criteria

1. WHEN the Executor receives an intent of type generate_animation, THE Manim_Renderer SHALL generate syntactically valid Python code using the Manim library.
2. WHEN the Manim_Renderer produces code, THE Manim_Renderer SHALL generate code that passes Python syntax validation (ast.parse).
3. THE Manim_Renderer SHALL generate code that imports only from the manim library and Python standard library.
4. WHEN the generated Manim code is executed, THE Manim_Renderer SHALL produce a rendered video file or return an execution error with details.
5. IF Manim rendering fails due to a code error, THEN THE Executor SHALL return the error traceback and the generated code for user inspection.

### Requirement 5: General Response Handling

**User Story:** As a user, I want to ask general questions and receive helpful text responses, so that I can get information without needing a specific tool.

#### Acceptance Criteria

1. WHEN the Executor receives an intent of type general_response, THE Executor SHALL generate a text response using the current LLM provider.
2. THE Executor SHALL return the response within 30 seconds or return a timeout error.
3. IF the LLM provider returns an error for a general_response intent, THEN THE Executor SHALL retry with the next available provider before returning an error to the user.

### Requirement 6: Free LLM API Provider Rotation

**User Story:** As a system operator, I want the chatbot to rotate across free LLM providers, so that rate limits are distributed and the system remains available without paid API costs.

#### Acceptance Criteria

1. THE LLM_Provider_Pool SHALL support the following providers: Groq, Cerebras, Google AI Studio, OpenRouter, GitHub Models, and Mistral.
2. THE LLM_Provider_Pool SHALL implement round-robin rotation, selecting the next available provider for each LLM call.
3. WHEN a provider returns HTTP 429 (rate limit), THE LLM_Provider_Pool SHALL mark that provider as rate-limited with a 60-second cooldown and immediately try the next provider.
4. THE LLM_Provider_Pool SHALL track per-provider request counts (requests per minute and requests per day) and skip providers that have exceeded their known limits.
5. IF all providers are rate-limited or unavailable, THEN THE LLM_Provider_Pool SHALL return a graceful error message indicating estimated retry time.
6. THE LLM_Provider_Pool SHALL expose a health-check endpoint showing current provider availability status without exposing API keys.

### Requirement 7: Stateless Request Processing

**User Story:** As a developer, I want each request to be processed independently without shared state, so that the MVP validates the core pipeline without persistence dependencies.

#### Acceptance Criteria

1. THE API_Gateway SHALL treat each incoming request as independent with no reference to previous requests.
2. THE API_Gateway SHALL not persist any session data between requests (no Redis, no database writes).
3. WHEN a clarification flow occurs, THE API_Gateway SHALL maintain clarification state only within the single request-response lifecycle using in-memory state.
4. THE API_Gateway SHALL log request metadata (timestamp, intent, confidence, provider_used, duration) to stdout for observability without persisting to a database.

### Requirement 8: FastAPI Backend

**User Story:** As a developer, I want a clean FastAPI backend that exposes the chatbot pipeline as REST endpoints, so that the frontend can communicate with the LangGraph pipeline.

#### Acceptance Criteria

1. THE API_Gateway SHALL expose a POST /api/chat endpoint that accepts a JSON body with a "message" field (string, text only).
2. THE API_Gateway SHALL reject requests containing file uploads or binary data with HTTP 400 and a descriptive error message.
3. THE API_Gateway SHALL return responses as JSON with fields: response (string), intent (string), confidence (float), diagram_code (string or null), manim_code (string or null).
4. THE API_Gateway SHALL enforce input length validation (maximum 2000 characters) and return HTTP 400 for oversized messages.
5. THE API_Gateway SHALL enforce CORS policy allowing only configured frontend origins.
6. IF an unhandled exception occurs, THEN THE API_Gateway SHALL return HTTP 500 with a generic error message without exposing internal details.

### Requirement 9: React Chat Frontend

**User Story:** As a user, I want a simple chat interface to interact with the chatbot, so that I can send messages and see responses including diagrams and animations.

#### Acceptance Criteria

1. THE Chat_UI SHALL display a message input field and a send button for submitting text messages.
2. THE Chat_UI SHALL display bot responses in a chat bubble format with clear visual distinction between user and bot messages.
3. WHEN the response contains diagram_code (Mermaid.js), THE Chat_UI SHALL render the diagram inline using a Mermaid.js rendering library.
4. WHEN the response contains manim_code, THE Chat_UI SHALL display the Python code in a syntax-highlighted code block with a copy button.
5. WHEN the bot asks a clarification question, THE Chat_UI SHALL display it as a regular bot message that the user can respond to naturally.
6. WHILE waiting for a response, THE Chat_UI SHALL display a loading indicator.
7. IF the API returns an error, THEN THE Chat_UI SHALL display a user-friendly error message.

### Requirement 10: Input Validation and Security

**User Story:** As a system operator, I want all user input to be validated and sanitized, so that the system is protected from prompt injection and malformed requests.

#### Acceptance Criteria

1. THE API_Gateway SHALL sanitize all user input before inclusion in LLM prompts to mitigate prompt injection attacks.
2. THE API_Gateway SHALL accept only text input (content-type application/json with string message field).
3. THE API_Gateway SHALL enforce per-IP rate limiting (default 20 requests per minute) and return HTTP 429 when exceeded.
4. THE API_Gateway SHALL store LLM API keys exclusively in environment variables, never in code or response payloads.
5. IF a request fails input validation, THEN THE API_Gateway SHALL return HTTP 400 with a description of the validation failure without echoing back the invalid input.
