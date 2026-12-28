"""Security headers, sliding-window rate limiter, and structured access logging middleware."""
from __future__ import annotations

from collections import defaultdict, deque
import logging
import time
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .config import settings

logger = logging.getLogger('chargersetu.http')

RATE_LIMITED_PREFIXES = (
    '/api/v1/auth/login',
    '/api/v1/auth/setup',
    '/api/v1/public/payment-orders',
    '/api/v1/public/complaints',
    '/api/v1/mobile/auth/',
)


class SecurityAndRateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def reset_limits(self) -> None:
        self._hits.clear()

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        limit = max(0, int(settings.rate_limit_per_minute or 0))
        if limit > 0 and request.method.upper() in {'POST', 'PUT', 'PATCH'} and any(path.startswith(p) for p in RATE_LIMITED_PREFIXES):
            ip = request.client.host if request.client else 'unknown'
            bucket = f'{ip}:{path}'
            now = time.monotonic()
            q = self._hits[bucket]
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= limit:
                return JSONResponse(
                    {'detail': 'Rate limit exceeded. Please wait before retrying.'},
                    status_code=429,
                    headers={'Retry-After': '60'},
                )
            q.append(now)

        t0 = time.monotonic()
        response = await call_next(request)
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)

        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'DENY')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers.setdefault('Permissions-Policy', 'geolocation=(), microphone=()')
        response.headers.setdefault('X-Response-Time-Ms', str(elapsed_ms))

        if not path.startswith('/assets/'):
            logger.info('method=%s path=%s status=%s duration_ms=%s', request.method, path, response.status_code, elapsed_ms)
        return response
