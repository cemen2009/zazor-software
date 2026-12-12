import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.bootstrap import bootstrap
from app.config import Settings
from app.db import create_database_engine, create_session_factory
from app.errors import install_error_handlers
from app.logging_config import configure_logging
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.balances.router import router as balances_router
from app.modules.cards.router import router as cards_router
from app.modules.deals.router import router as deals_router
from app.modules.imports.router import router as imports_router
from app.modules.plans.router import router as plans_router
from app.modules.settings.router import router as settings_router
from app.modules.stats.router import router as stats_router
from app.modules.warmup.router import router as warmup_router
from app.security import dummy_password_hash
from app.web import install_security, install_spa

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings()
    configure_logging(app_settings.log_level)
    engine = create_database_engine(app_settings.database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            await dummy_password_hash()
            async with app.state.session_factory() as session:
                await bootstrap(session, app_settings)
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="ZAZOR API",
        version="1.0.0",
        openapi_url="/api/v1/openapi.json",
        docs_url=None if app_settings.environment == "prod" else "/api/v1/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.db_engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.settings = app_settings
    install_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(cards_router)
    app.include_router(balances_router)
    app.include_router(deals_router)
    app.include_router(settings_router)
    app.include_router(plans_router)
    app.include_router(stats_router)
    app.include_router(imports_router)
    app.include_router(admin_router)
    app.include_router(warmup_router)

    @app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        request_id = uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "HTTP request",
            extra={
                "event": "http.request",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return response

    install_security(app, production=app_settings.environment == "prod")

    @app.get("/healthz", include_in_schema=True)
    async def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @app.get("/readyz", include_in_schema=True)
    async def readyz() -> JSONResponse:
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok"})

    # Last: the SPA catch-all must not shadow API or health routes.
    install_spa(app, app_settings.static_dir)
    return app
