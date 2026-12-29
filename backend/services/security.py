"""Security utilities: rate limiting, validation, sanitization, error handlers, CORS, and log redaction."""
from collections import deque
import logging
import os
import re
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("researchpilot.security")

TOPIC_MIN_LENGTH = 3
TOPIC_MAX_LENGTH = 500

_DEFAULT_DEV_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

_STATUS_CODE_MAP = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
}

# Secret patterns for log and error redaction
_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"gsk_[A-Za-z0-9_\-]{6,}"), "gsk_[REDACTED]"),
    (re.compile(r"tvly-[A-Za-z0-9_\-]{4,}"), "tvly-[REDACTED]"),
    (re.compile(r"sbp_[A-Za-z0-9_\-]{6,}"), "sbp_[REDACTED]"),
    (re.compile(r"sb_secret_[A-Za-z0-9_\-]{6,}"), "sb_secret_[REDACTED]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer [REDACTED]"),
    (
        re.compile(r"postgres(?:ql)?(?:\+[a-z0-9_]+)?://[^\s'\"`\]\)]+", re.IGNORECASE),
        "postgresql://[REDACTED]",
    ),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)?\b"),
        "[REDACTED_JWT]",
    ),
]

# Markdown / HTML XSS sanitization patterns
_SCRIPT_BLOCK_RE = re.compile(r"<\s*script\b[^>]*>[\s\S]*?<\s*/\s*script\s*>", re.IGNORECASE)
_SCRIPT_TAG_RE = re.compile(r"<\s*/?\s*script\b[^>]*>", re.IGNORECASE)
_IFRAME_BLOCK_RE = re.compile(r"<\s*iframe\b[^>]*>[\s\S]*?<\s*/\s*iframe\s*>", re.IGNORECASE)
_IFRAME_TAG_RE = re.compile(r"<\s*/?\s*iframe\b[^>]*>", re.IGNORECASE)
_DANGEROUS_TAG_BLOCK_RE = re.compile(
    r"<\s*(?:object|embed|style)\b[^>]*>[\s\S]*?<\s*/\s*(?:object|embed|style)\s*>",
    re.IGNORECASE,
)
_DANGEROUS_TAG_RE = re.compile(r"<\s*/?\s*(?:object|embed|style)\b[^>]*>", re.IGNORECASE)
_EVENT_HANDLER_RE = re.compile(
    r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
_MD_UNSAFE_LINK_RE = re.compile(
    r"(!?\[[^\]]*\])\(\s*(?:javascript|vbscript|data)\s*:[^)]*\)",
    re.IGNORECASE,
)
_HTML_UNSAFE_ATTR_RE = re.compile(
    r"""(\b(?:href|src|action|formaction)\s*=\s*)(?:"\s*(?:javascript|vbscript|data):[^"]*"|'\s*(?:javascript|vbscript|data):[^']*')""",
    re.IGNORECASE,
)
_RAW_DANGEROUS_URI_RE = re.compile(
    r"(?:javascript|vbscript)\s*:|data\s*:\s*text/html",
    re.IGNORECASE,
)


def redact_secrets(text: str) -> str:
    """Redact API keys, Bearer tokens, PostgreSQL URLs, and JWTs from strings."""
    if not isinstance(text, str):
        text = str(text)
    cleaned = text
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def _redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_redact_obj(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_obj(item) for item in value)
    if isinstance(value, dict):
        return {k: _redact_obj(v) for k, v in value.items()}
    return redact_secrets(str(value))


class RedactingFilter(logging.Filter):
    """Python logging filter that strips secrets from log messages, args, and exceptions."""

    _formatter = logging.Formatter()

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            record.args = _redact_obj(record.args)
        if record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)
        elif record.exc_info:
            formatted = self._formatter.formatException(record.exc_info)
            record.exc_text = redact_secrets(formatted)
            record.exc_info = None
        return True


def install_log_redaction() -> RedactingFilter:
    """Attach RedactingFilter idempotently to root and core server loggers."""
    filt = RedactingFilter()
    logger_names = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "httpx", "sqlalchemy")
    for name in logger_names:
        target = logging.getLogger(name)
        if not any(isinstance(f, RedactingFilter) for f in target.filters):
            target.addFilter(filt)
        for handler in target.handlers:
            if not any(isinstance(f, RedactingFilter) for f in handler.filters):
                handler.addFilter(filt)
    return filt


def validate_topic(value: str) -> str:
    """Validate and normalize a research topic string."""
    if not isinstance(value, str):
        raise ValueError("topic must be a string")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("topic must not contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("topic must not be empty")
    if len(cleaned) < TOPIC_MIN_LENGTH:
        raise ValueError(f"topic must be at least {TOPIC_MIN_LENGTH} characters")
    if len(cleaned) > TOPIC_MAX_LENGTH:
        raise ValueError(f"topic must be at most {TOPIC_MAX_LENGTH} characters")
    return cleaned


def sanitize_url(url: Optional[str]) -> Optional[str]:
    """Allow only valid http:// and https:// URLs; return None for unsafe or malformed URLs."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    if any(ch.isspace() for ch in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return None
    if not parsed.netloc:
        return None
    return cleaned


def sanitize_markdown(text: Optional[str]) -> str:
    """Strip unsafe HTML tags, inline event handlers, and javascript:/data: URIs from markdown."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)

    cleaned = _SCRIPT_BLOCK_RE.sub("", text)
    cleaned = _SCRIPT_TAG_RE.sub("", cleaned)
    cleaned = _IFRAME_BLOCK_RE.sub("", cleaned)
    cleaned = _IFRAME_TAG_RE.sub("", cleaned)
    cleaned = _DANGEROUS_TAG_BLOCK_RE.sub("", cleaned)
    cleaned = _DANGEROUS_TAG_RE.sub("", cleaned)
    cleaned = _EVENT_HANDLER_RE.sub("", cleaned)
    cleaned = _MD_UNSAFE_LINK_RE.sub(r"\1(#)", cleaned)
    cleaned = _HTML_UNSAFE_ATTR_RE.sub(r'\1"#"', cleaned)
    cleaned = _RAW_DANGEROUS_URI_RE.sub("", cleaned)
    return cleaned


def _is_production_env() -> bool:
    for var in ("VERCEL_ENV", "ENVIRONMENT", "ENV"):
        if os.getenv(var, "").strip().lower() == "production":
            return True
    return False


def get_cors_origins() -> list[str]:
    """Return explicit CORS origins without wildcard '*' or broad regexes."""
    origins: list[str] = []
    seen: set[str] = set()

    def _add_origin(raw: str) -> None:
        candidate = raw.strip().rstrip("/")
        if not candidate or "*" in candidate:
            return
        safe = sanitize_url(candidate)
        if not safe:
            return
        parsed = urlparse(safe)
        normalized = f"{parsed.scheme.lower()}://{parsed.netloc}"
        if normalized not in seen:
            seen.add(normalized)
            origins.append(normalized)

    if not _is_production_env():
        for dev_origin in _DEFAULT_DEV_ORIGINS:
            _add_origin(dev_origin)

    for raw_item in os.getenv("CORS_ORIGINS", "").split(","):
        _add_origin(raw_item)

    frontend_url = os.getenv("FRONTEND_URL", "")
    if frontend_url:
        _add_origin(frontend_url)

    return origins


def build_error_payload(
    code: str,
    message: str,
    detail: Any = None,
) -> dict[str, Any]:
    """Build a consistent error response envelope preserving FastAPI's 'detail' key."""
    safe_message = redact_secrets(message)
    safe_detail = _redact_obj(detail) if detail is not None else safe_message
    return {
        "error": {
            "code": code,
            "message": safe_message,
        },
        "detail": safe_detail,
    }


def _extract_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        first = forwarded_for.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class RateLimiter:
    """In-memory sliding-window FastAPI rate-limiter dependency."""

    _instances: list["RateLimiter"] = []
    _registry_lock = threading.Lock()

    def __init__(
        self,
        name: str,
        max_requests: int = 10,
        window_seconds: int = 60,
        env_var: Optional[str] = None,
    ):
        self.name = name
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.env_var = env_var
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        with self._registry_lock:
            self._instances.append(self)

    def _effective_limit(self) -> int:
        if self.env_var:
            raw = os.getenv(self.env_var, "").strip()
            if raw:
                try:
                    return max(1, int(raw))
                except ValueError:
                    pass
        return self.max_requests

    def _effective_window(self) -> int:
        raw = os.getenv("RATE_LIMIT_WINDOW_SECONDS", "").strip()
        if raw:
            try:
                return max(1, int(raw))
            except ValueError:
                pass
        return self.window_seconds

    def reset(self) -> None:
        """Clear all recorded request timestamps for this limiter."""
        with self._lock:
            self._buckets.clear()

    @classmethod
    def reset_all(cls) -> None:
        """Clear recorded request timestamps across all RateLimiter instances."""
        with cls._registry_lock:
            instances = list(cls._instances)
        for instance in instances:
            instance.reset()

    def __call__(self, request: Request) -> None:
        enabled = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower()
        if enabled in ("0", "false", "no", "off"):
            return

        limit = self._effective_limit()
        window = self._effective_window()
        key = f"{self.name}:{_extract_client_ip(request)}"
        now = time.monotonic()
        cutoff = now - window

        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window - (now - bucket[0])) + 1)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {self.name}. Try again in {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)


def rate_limit(
    name: str,
    max_requests: int = 10,
    window_seconds: int = 60,
    env_var: Optional[str] = None,
) -> RateLimiter:
    """Factory creating a RateLimiter FastAPI dependency."""
    return RateLimiter(
        name=name,
        max_requests=max_requests,
        window_seconds=window_seconds,
        env_var=env_var,
    )


def reset_rate_limits() -> None:
    """Reset all in-memory rate-limit sliding windows (useful in tests)."""
    RateLimiter.reset_all()


login_rate_limiter = rate_limit(
    "login", max_requests=10, window_seconds=60, env_var="RATE_LIMIT_LOGIN"
)
register_rate_limiter = rate_limit(
    "register", max_requests=5, window_seconds=60, env_var="RATE_LIMIT_REGISTER"
)
research_rate_limiter = rate_limit(
    "research", max_requests=10, window_seconds=60, env_var="RATE_LIMIT_RESEARCH"
)
chat_rate_limiter = rate_limit(
    "chat", max_requests=20, window_seconds=60, env_var="RATE_LIMIT_CHAT"
)
upload_rate_limiter = rate_limit(
    "upload", max_requests=10, window_seconds=60, env_var="RATE_LIMIT_UPLOAD"
)


def install_error_handlers(app: FastAPI) -> None:
    """Install consistent exception handlers and log redaction on a FastAPI app."""
    logger.disabled = False
    install_log_redaction()

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODE_MAP.get(exc.status_code, f"http_{exc.status_code}")
        raw_detail = exc.detail
        message = raw_detail if isinstance(raw_detail, str) else f"Request failed ({exc.status_code})"
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(code, message, detail=raw_detail),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = []
        messages = []
        for err in exc.errors():
            clean_err = {
                k: _redact_obj(v)
                for k, v in err.items()
                if k != "input"
            }
            loc = ".".join(str(part) for part in clean_err.get("loc", []))
            msg = str(clean_err.get("msg", "Invalid input"))
            messages.append(f"{loc}: {msg}" if loc else msg)
            sanitized_errors.append(clean_err)
        summary = "; ".join(messages) if messages else "Request validation failed."
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=build_error_payload("validation_error", summary, detail=sanitized_errors),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled error during %s %s: %s",
            request.method,
            request.url.path,
            redact_secrets(f"{type(exc).__name__}: {exc}"),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=build_error_payload(
                "internal_error",
                "An unexpected internal error occurred.",
            ),
        )
