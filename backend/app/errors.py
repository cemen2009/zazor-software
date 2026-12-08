from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str,
        errors: list[Mapping[str, str]] | None = None,
    ) -> None:
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.errors = errors
        super().__init__(detail)


class BadRequestError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(400, code, "Bad Request", detail)


class UnauthorizedError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(401, code, "Unauthorized", detail)


class ForbiddenError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(403, code, "Forbidden", detail)


class NotFoundError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(404, code, "Not Found", detail)


class ConflictError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(409, code, "Conflict", detail)


class PreconditionFailedError(AppError):
    def __init__(self, detail: str = "Resource version does not match") -> None:
        super().__init__(412, "precondition_failed", "Precondition Failed", detail)


class PreconditionRequiredError(AppError):
    def __init__(self, detail: str = "If-Match header is required") -> None:
        super().__init__(428, "precondition_required", "Precondition Required", detail)


class UnprocessableEntityError(AppError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(422, code, "Unprocessable Entity", detail)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        body: dict[str, Any] = {
            "type": "about:blank",
            "title": exc.title,
            "status": exc.status,
            "detail": exc.detail,
            "code": exc.code,
        }
        if exc.errors is not None:
            body["errors"] = exc.errors
        return JSONResponse(body, status_code=exc.status, media_type="application/problem+json")

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in error["loc"][1:]),
                "message": error["msg"],
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            {
                "type": "about:blank",
                "title": "Unprocessable Entity",
                "status": 422,
                "detail": "Request validation failed",
                "code": "validation_error",
                "errors": errors,
            },
            status_code=422,
            media_type="application/problem+json",
        )
