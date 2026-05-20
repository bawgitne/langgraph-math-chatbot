"""Tests for the FastAPI application endpoints."""

import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app, rate_limiter


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """Reset rate limiter state between tests."""
    rate_limiter.reset()
    yield
    rate_limiter.reset()


@pytest.fixture
def client():
    """Create a test client for the FastAPI app."""
    return TestClient(app)


class TestHealthEndpoint:
    """Tests for GET /api/health."""

    def test_health_returns_200(self, client):
        """Health endpoint returns 200 with provider status."""
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        # Should return a dict with provider names as keys
        assert isinstance(data, dict)

    def test_health_does_not_expose_api_keys(self, client):
        """Health endpoint does not expose API key values."""
        response = client.get("/api/health")
        data = response.json()
        # Check that no value contains actual key patterns
        for provider_name, status in data.items():
            assert "api_key" not in str(status).lower() or status.get("has_api_key") in (True, False)
            # Ensure no raw key values are present
            assert "sk-" not in str(status)
            assert "gsk_" not in str(status)


class TestChatEndpointValidation:
    """Tests for POST /api/chat input validation."""

    def test_empty_message_returns_422(self, client):
        """Empty message fails Pydantic validation (min_length=1)."""
        response = client.post("/api/chat", json={"message": ""})
        assert response.status_code == 422

    def test_missing_message_field_returns_422(self, client):
        """Missing message field returns 422."""
        response = client.post("/api/chat", json={})
        assert response.status_code == 422

    def test_message_too_long_returns_422(self, client):
        """Message exceeding 2000 chars fails Pydantic validation."""
        long_message = "a" * 2001
        response = client.post("/api/chat", json={"message": long_message})
        assert response.status_code == 422

    def test_non_json_content_type_returns_422(self, client):
        """Non-JSON content type returns 422."""
        response = client.post("/api/chat", content="plain text", headers={"Content-Type": "text/plain"})
        assert response.status_code == 422


class TestChatEndpointRateLimiting:
    """Tests for rate limiting on POST /api/chat."""

    @patch("app.main.invoke_graph", new_callable=AsyncMock)
    def test_rate_limit_returns_429(self, mock_invoke, client):
        """After 20 requests, subsequent requests return 429."""
        mock_invoke.return_value = {
            "response": "test",
            "current_intent": "general_response",
            "intent_confidence": 0.9,
            "diagram_code": None,
            "manim_code": None,
            "provider_used": "groq",
        }

        # Send 20 requests (should all succeed)
        for _ in range(20):
            response = client.post("/api/chat", json={"message": "hello"})
            assert response.status_code == 200

        # 21st request should be rate limited
        response = client.post("/api/chat", json={"message": "hello"})
        assert response.status_code == 429
        data = response.json()
        assert "error" in data
        assert "rate limit" in data["error"].lower()


class TestChatEndpointSuccess:
    """Tests for successful POST /api/chat responses."""

    @patch("app.main.invoke_graph", new_callable=AsyncMock)
    def test_successful_response_structure(self, mock_invoke, client):
        """Successful response contains all required fields."""
        mock_invoke.return_value = {
            "response": "Here is your diagram",
            "current_intent": "draw_diagram",
            "intent_confidence": 0.95,
            "diagram_code": "graph TD\n  A-->B",
            "manim_code": None,
            "provider_used": "groq",
        }

        response = client.post("/api/chat", json={"message": "draw a flowchart"})
        assert response.status_code == 200
        data = response.json()

        # Verify all required fields are present
        assert "response" in data
        assert "intent" in data
        assert "confidence" in data
        assert "diagram_code" in data
        assert "manim_code" in data

        # Verify types
        assert isinstance(data["response"], str)
        assert isinstance(data["intent"], str)
        assert isinstance(data["confidence"], float)
        assert data["confidence"] >= 0.0
        assert data["confidence"] <= 1.0

    @patch("app.main.invoke_graph", new_callable=AsyncMock)
    def test_general_response_no_code(self, mock_invoke, client):
        """General response has null diagram_code and manim_code."""
        mock_invoke.return_value = {
            "response": "Hello! How can I help?",
            "current_intent": "general_response",
            "intent_confidence": 0.85,
            "diagram_code": None,
            "manim_code": None,
            "provider_used": "cerebras",
        }

        response = client.post("/api/chat", json={"message": "hi"})
        assert response.status_code == 200
        data = response.json()
        assert data["diagram_code"] is None
        assert data["manim_code"] is None


class TestChatEndpointErrors:
    """Tests for error handling on POST /api/chat."""

    @patch("app.main.invoke_graph", new_callable=AsyncMock)
    def test_all_providers_unavailable_returns_503(self, mock_invoke, client):
        """AllProvidersUnavailableError returns 503."""
        from app.services.provider_rotator import AllProvidersUnavailableError

        mock_invoke.side_effect = AllProvidersUnavailableError(estimated_retry_seconds=45)

        response = client.post("/api/chat", json={"message": "hello"})
        assert response.status_code == 503
        data = response.json()
        assert "error" in data
        assert "unavailable" in data["error"].lower()
        assert "45" in data["error"]

    @patch("app.main.invoke_graph", new_callable=AsyncMock)
    def test_unhandled_exception_returns_500(self, mock_invoke, client):
        """Unhandled exceptions return 500 with generic message."""
        mock_invoke.side_effect = RuntimeError("Something broke internally")

        response = client.post("/api/chat", json={"message": "hello"})
        assert response.status_code == 500
        data = response.json()
        assert "error" in data
        # Should NOT expose internal details
        assert "Something broke internally" not in data["error"]
        assert "internal" in data["error"].lower() or "server error" in data["error"].lower()


class TestCORSMiddleware:
    """Tests for CORS configuration."""

    def test_cors_allows_configured_origin(self, client):
        """CORS allows the default configured origin."""
        response = client.options(
            "/api/chat",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"

    def test_cors_rejects_unconfigured_origin(self, client):
        """CORS does not allow unconfigured origins."""
        response = client.options(
            "/api/chat",
            headers={
                "Origin": "http://evil.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        # FastAPI CORS middleware won't include the origin header for disallowed origins
        allow_origin = response.headers.get("access-control-allow-origin")
        assert allow_origin != "http://evil.com"
