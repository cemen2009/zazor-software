from fastapi import APIRouter, Request, Response, status

from app.config import Settings
from app.deps import CurrentUserDep, RequestContextDep, SessionDep
from app.errors import UnauthorizedError
from app.modules.auth import service
from app.modules.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    MeResponse,
    RegisterRequest,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_refresh_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key="zazor_rt",
        value=token,
        max_age=settings.refresh_ttl_days * 24 * 60 * 60,
        path="/api/v1/auth",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="strict",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    request_context: RequestContextDep,
) -> AuthResponse:
    # TODO(security): add rate limiting and account lockout for login/register (e.g. slowapi or Postgres-backed counters)
    settings: Settings = request.app.state.settings
    result = await service.register(
        session,
        settings,
        body.email,
        body.password,
        body.display_name,
        request_context,
    )
    _set_refresh_cookie(response, result.refresh_token, settings)
    return result.response


@router.post("/login", response_model=AuthResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    request_context: RequestContextDep,
) -> AuthResponse:
    # TODO(security): add rate limiting and account lockout for login/register (e.g. slowapi or Postgres-backed counters)
    settings: Settings = request.app.state.settings
    result = await service.login(
        session,
        settings,
        body.email,
        body.password,
        request_context,
    )
    _set_refresh_cookie(response, result.refresh_token, settings)
    return result.response


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    request_context: RequestContextDep,
) -> AuthResponse:
    raw_token = request.cookies.get("zazor_rt")
    if raw_token is None:
        raise UnauthorizedError("invalid_refresh_token", "Invalid refresh token")
    settings: Settings = request.app.state.settings
    result = await service.refresh(session, settings, raw_token, request_context)
    _set_refresh_cookie(response, result.refresh_token, settings)
    return result.response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: SessionDep,
    request_context: RequestContextDep,
) -> Response:
    await service.logout(session, request.cookies.get("zazor_rt"), request_context)
    response.delete_cookie(
        key="zazor_rt",
        path="/api/v1/auth",
        secure=request.app.state.settings.secure_cookies,
        httponly=True,
        samesite="strict",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=MeResponse)
async def me(current_user: CurrentUserDep) -> MeResponse:
    return MeResponse(
        id=str(current_user.id),
        email=current_user.email,
        display_name=current_user.display_name,
        timezone=current_user.timezone,
        roles=list(current_user.roles),
        permissions=list(current_user.permissions),
    )


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: CurrentUserDep,
    session: SessionDep,
    request_context: RequestContextDep,
) -> Response:
    await service.change_password(
        session,
        current_user.id,
        body.current_password,
        body.new_password,
        request.cookies.get("zazor_rt"),
        request_context,
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
