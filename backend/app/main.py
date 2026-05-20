"""FastAPI application for the LangGraph AI Chatbot MVP.

Exposes POST /api/chat and GET /api/health endpoints with CORS,
rate limiting, input validation, and request logging.
"""

import logging
import json
import os
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Ensure FFmpeg is in PATH (needed for Manim rendering on Windows)
import sys
_ffmpeg_dirs = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages",
                 "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe", "ffmpeg-8.1.1-full_build", "bin"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links"),
    r"C:\ffmpeg\bin",
]
for _d in _ffmpeg_dirs:
    if os.path.isdir(_d) and _d not in os.environ.get("PATH", ""):
        os.environ["PATH"] = _d + ";" + os.environ.get("PATH", "")
        break

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse

from app.lesson_generator import generate_lesson, generate_lesson_with_trace
from app.pipeline import run_pipeline, fix_manim_code
from app.models.api import ChatRequest, ErrorResponse, LessonResponse
from app.services.provider_rotator import AllProvidersUnavailableError, LLMProviderRotator
from app.services.rate_limiter import RateLimiter
from app.services.sanitizer import sanitize_input, validate_input

# Configure stdout logging
logger = logging.getLogger("chatbot")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)

# Module-level instances
rate_limiter = RateLimiter()
provider_rotator = LLMProviderRotator()

# CORS configuration from environment
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:5174").split(",")

app = FastAPI(title="LangGraph AI Chatbot MVP")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/video/{video_id}")
async def serve_video(video_id: str):
    """Serve a rendered Manim video file by ID.

    Videos are stored in backend/media/render_{id}/.
    """
    import glob

    # Security: only allow alphanumeric video IDs
    if not video_id.isalnum():
        return JSONResponse(status_code=400, content={"error": "Invalid video ID"})

    # Search for the video in media directory
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    media_dir = os.path.join(base_dir, "media", f"render_{video_id}")
    pattern = os.path.join(media_dir, "**", "*.mp4")
    files = glob.glob(pattern, recursive=True)

    if not files:
        return JSONResponse(status_code=404, content={"error": "Video not found"})

    return FileResponse(
        files[0],
        media_type="video/mp4",
        filename=f"animation_{video_id}.mp4",
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch all unhandled exceptions and return a generic 500 error.

    Does NOT expose internal details to the client.
    """
    logger.error("Unhandled exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"error": "An internal server error occurred.", "detail": None},
    )


@app.post("/api/chat", response_model=LessonResponse, responses={400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
async def chat_endpoint(request: ChatRequest, req: Request) -> LessonResponse:
    """Main chat endpoint.

    Validates input, sanitizes message, runs the multi-agent pipeline,
    and returns a structured LessonResponse with typed blocks.
    """
    import json as json_mod

    start_time = time.time()

    # Get client IP
    client_ip = req.client.host if req.client else "unknown"

    # Check rate limit
    if rate_limiter.is_rate_limited(client_ip):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Please wait before sending more requests.", "detail": None},
        )

    # Record the request for rate limiting
    rate_limiter.record_request(client_ip)

    # Validate input
    is_valid, error_message = validate_input(request.message)
    if not is_valid:
        return JSONResponse(
            status_code=400,
            content={"error": error_message, "detail": None},
        )

    # Sanitize input
    sanitized_message = sanitize_input(request.message)

    # Run multi-agent pipeline and collect the result
    try:
        result = None
        async for event in run_pipeline(sanitized_message, provider_rotator):
            if '"type": "result"' in event:
                data_str = event.replace("data: ", "").strip()
                data = json_mod.loads(data_str)
                if data.get("type") == "result":
                    result = LessonResponse(title=data["title"], blocks=data["blocks"])

        if not result:
            result = LessonResponse(title="Error", blocks=[{"type": "TEXT", "content": "No response generated."}])

    except AllProvidersUnavailableError as e:
        return JSONResponse(
            status_code=503,
            content={
                "error": f"All AI providers are temporarily unavailable. Please retry in {e.estimated_retry_seconds} seconds.",
                "detail": None,
            },
        )
    except Exception:
        logger.error("Unhandled exception: %s", "internal error")
        return JSONResponse(
            status_code=500,
            content={"error": "An internal server error occurred.", "detail": None},
        )

    # Log to stdout
    duration_ms = int((time.time() - start_time) * 1000)
    log_timestamp = datetime.now(timezone.utc).isoformat()
    provider_used = provider_rotator.last_provider_used or "unknown"
    logger.info(
        "timestamp=%s title=%s blocks=%d provider=%s duration_ms=%d",
        log_timestamp,
        result.title,
        len(result.blocks),
        provider_used,
        duration_ms,
    )

    return result


@app.post("/api/render-manim")
async def render_manim_endpoint(request: Request):
    """Render Manim code to MP4 video asynchronously.

    Accepts JSON body with "code" field containing valid Manim Python code.
    Returns video_url when rendering is complete.
    """
    import json as json_mod

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON body"})

    code = body.get("code", "")
    if not code or not isinstance(code, str):
        return JSONResponse(status_code=400, content={"error": "Missing 'code' field"})

    from app.tools.manim_renderer import render_manim_video
    import re as re_mod

    video_path, error = await render_manim_video(code)

    if video_path:
        # Extract render ID from path
        match = re_mod.search(r"render_([a-f0-9]+)", video_path)
        video_id = match.group(1) if match else ""
        video_url = f"/api/video/{video_id}"
        return JSONResponse(content={"video_url": video_url, "error": None})
    else:
        return JSONResponse(content={"video_url": None, "error": error})


@app.post("/api/fix-code")
async def fix_code_endpoint(request: Request):
    """Fix broken manim-web code using LLM. Frontend sends code + error, gets fixed code back."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})

    code = body.get("code", "")
    error_msg = body.get("error", "")

    if not code:
        return JSONResponse(status_code=400, content={"error": "Missing 'code' field"})

    try:
        fixed_code = await fix_manim_code(code, error_msg, provider_rotator)
        return JSONResponse(content={"code": fixed_code, "error": None})
    except Exception as e:
        return JSONResponse(content={"code": None, "error": str(e)})


@app.get("/api/health")
async def health_check() -> dict:
    """Return provider availability status."""
    return provider_rotator.get_health_status()


@app.post("/api/chat/stream")
async def chat_stream_endpoint(request: ChatRequest, req: Request):
    """SSE streaming endpoint that emits a single lesson result event.

    Simplified: calls generate_lesson and emits the result as one SSE event,
    followed by a done event.
    """
    import json

    # Get client IP
    client_ip = req.client.host if req.client else "unknown"

    # Check rate limit
    if rate_limiter.is_rate_limited(client_ip):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Please wait before sending more requests.", "detail": None},
        )

    # Record the request for rate limiting
    rate_limiter.record_request(client_ip)

    # Validate input
    is_valid, error_message = validate_input(request.message)
    if not is_valid:
        return JSONResponse(
            status_code=400,
            content={"error": error_message, "detail": None},
        )

    # Sanitize input
    sanitized_message = sanitize_input(request.message)

    async def event_generator():
        """Run real multi-agent pipeline with sequential LLM calls."""
        try:
            async for event in run_pipeline(sanitized_message, provider_rotator):
                yield event
        except AllProvidersUnavailableError as e:
            yield f"data: {json.dumps({'type': 'node_update', 'node': 'math_solver', 'status': 'error', 'model': None, 'detail': str(e)})}\n\n"
            yield f"data: {json.dumps({'type': 'result', 'title': 'Error', 'blocks': [{'type': 'TEXT', 'content': str(e)}]})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception:
            yield f"data: {json.dumps({'type': 'node_update', 'node': 'math_solver', 'status': 'error', 'model': None, 'detail': 'Internal error'})}\n\n"
            yield f"data: {json.dumps({'type': 'result', 'title': 'Error', 'blocks': [{'type': 'TEXT', 'content': 'An internal server error occurred.'}]})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
