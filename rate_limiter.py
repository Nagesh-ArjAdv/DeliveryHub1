"""
Rate Limiting Module - Prevents brute force attacks on authentication endpoints.
"""

from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from fastapi import Request
from fastapi.responses import JSONResponse
import os
from dotenv import load_dotenv

load_dotenv()

# Rate limit configurations (configurable via environment variables)
LOGIN_RATE_LIMIT = os.getenv("LOGIN_RATE_LIMIT", "5/minute")
SIGNUP_RATE_LIMIT = os.getenv("SIGNUP_RATE_LIMIT", "3/minute")
PASSWORD_RESET_RATE_LIMIT = os.getenv("PASSWORD_RESET_RATE_LIMIT", "3/hour")
SET_PASSWORD_RATE_LIMIT = os.getenv("SET_PASSWORD_RATE_LIMIT", "5/hour")
INVITE_USER_RATE_LIMIT = os.getenv("INVITE_USER_RATE_LIMIT", "10/hour")
DEFAULT_RATE_LIMIT = os.getenv("DEFAULT_RATE_LIMIT", "100/minute")


def get_client_ip(request: Request) -> str:
    """Extract client IP address, handling proxies."""
    # Check for proxy headers
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()

    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip

    # Direct connection
    if request.client:
        return request.client.host

    return "unknown"


# Create limiter instance
limiter = Limiter(
    key_func=get_client_ip,
    default_limits=[DEFAULT_RATE_LIMIT],
    storage_uri="memory://",  # Use "redis://localhost:6379" for production
    strategy="fixed-window",
)


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    """Handle rate limit exceeded errors."""
    retry_after = getattr(exc, "retry_after", None)

    response_data = {
        "error": "rate_limit_exceeded",
        "message": "Too many requests. Please slow down and try again later.",
        "detail": str(exc.detail),
    }

    if retry_after:
        response_data["retry_after"] = retry_after

    response = JSONResponse(status_code=429, content=response_data)

    if retry_after:
        response.headers["Retry-After"] = str(retry_after)
    response.headers["X-RateLimit-Limit"] = str(exc.detail)

    return response


def setup_rate_limiting(app):
    """Initialize rate limiting for the FastAPI app."""
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
