"""Shared operator authentication and a bounded request budget for provider-backed endpoints."""
import base64
import hmac
import os
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse

_lock = threading.Lock()
_recent = deque()


async def protect_requests(request, call_next):
    path = request.url.path
    if path == "/health" or (request.method == "OPTIONS" and "access-control-request-method" in request.headers):
        return await call_next(request)
    password = os.getenv("ORBITAL_PASSWORD", "")
    local = request.client and request.client.host in ("127.0.0.1", "::1", "testclient")
    local_host = request.url.hostname in ("localhost", "127.0.0.1", "::1", "testserver")
    if password:
        expected = base64.b64encode(("orbital:" + password).encode())
        scheme, _, value = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "basic" or not hmac.compare_digest(value.encode(), expected):
            return JSONResponse({"detail": "Operator sign-in required."}, 401,
                                headers={"WWW-Authenticate": 'Basic realm="Aethreix"'})
    elif not (local and local_host):
        return JSONResponse({"detail": "Set ORBITAL_PASSWORD to enable remote access."}, 503)
    if path.startswith("/api/") and (request.method == "POST" or path.startswith("/api/catalog") or path in ("/api/status", "/api/orbital/health")):
        origin = request.headers.get("origin")
        allowed = [v.strip() for v in os.getenv("CORS_ORIGINS", "").split(",") if v.strip()]
        if origin and urlsplit(origin).netloc != request.url.netloc and origin not in allowed:
            return JSONResponse({"detail": "Origin is not allowed."}, 403)
        content_length = request.headers.get("content-length", "0")
        if content_length.isdecimal() and int(content_length) > 8_100_000:
            return JSONResponse({"detail": "Request is too large."}, 413)
        with _lock:
            now = time.monotonic()
            while _recent and _recent[0] <= now - 60:
                _recent.popleft()
            if len(_recent) >= 60:
                return JSONResponse({"detail": "Request budget reached."}, 429, headers={"Retry-After": "60"})
            _recent.append(now)
    return await call_next(request)
