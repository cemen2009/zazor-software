"""Same-origin serving of the built SPA, security headers and request size limits (DESIGN §10)."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

API_PREFIX = "/api/"
IMPORT_PATH = "/api/v1/import/"
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_BODY_BYTES = 256 * 1024

# Fonts are self-hosted (@fontsource), so no third-party origins are needed.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
IMMUTABLE = "public, max-age=31536000, immutable"


def _problem(status: int, code: str, title: str, detail: str) -> JSONResponse:
    return JSONResponse(
        {"type": "about:blank", "title": title, "status": status, "detail": detail, "code": code},
        status_code=status,
        media_type="application/problem+json",
    )


def install_security(app: FastAPI, *, production: bool) -> None:
    @app.middleware("http")
    async def security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
        limit = MAX_IMPORT_BYTES if request.url.path.startswith(IMPORT_PATH) else MAX_BODY_BYTES
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            response: Response = _problem(
                413, "payload_too_large", "Payload Too Large", "Request body is too large"
            )
        else:
            response = await call_next(request)
        headers = response.headers
        headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("Referrer-Policy", "same-origin")
        headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        headers.setdefault("X-Frame-Options", "DENY")
        if production:
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_errors_as_problems(request: Request, exc: StarletteHTTPException) -> Response:
        code = "not_found" if exc.status_code == 404 else f"http_{exc.status_code}"
        title = "Not Found" if exc.status_code == 404 else "Error"
        return _problem(exc.status_code, code, title, str(exc.detail))


def install_spa(app: FastAPI, static_dir: Path) -> None:
    """Serve ``static_dir`` (Vite build): hashed assets cached forever, everything else that is
    not ``/api/*`` falls back to ``index.html`` (hash routing), which is never cached."""
    root = static_dir.resolve()
    index = root / "index.html"
    if not index.is_file():
        return

    def spa_index() -> FileResponse:
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> Response:
        if full_path.startswith(API_PREFIX.strip("/")) or full_path in {"healthz", "readyz"}:
            return _problem(404, "not_found", "Not Found", "Not Found")
        candidate = (root / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(root):
            cache = IMMUTABLE if full_path.startswith("assets/") else "no-cache"
            return FileResponse(candidate, headers={"Cache-Control": cache})
        return spa_index()
