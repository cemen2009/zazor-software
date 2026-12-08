from collections.abc import AsyncIterator, Callable, Coroutine
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import ForbiddenError, UnauthorizedError
from app.modules.auth.repo import UserAccess, get_user_access
from app.security import InvalidAccessToken, decode_access_token


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str
    display_name: str | None
    timezone: str
    roles: tuple[str, ...]
    permissions: tuple[str, ...]


@dataclass(frozen=True)
class RequestContext:
    ip: IPv4Address | IPv6Address | None
    user_agent: str | None


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as session:
        yield session


async def get_request_context(request: Request) -> RequestContext:
    client = request.client
    try:
        client_ip = ip_address(client.host) if client is not None else None
    except ValueError:
        client_ip = None
    return RequestContext(ip=client_ip, user_agent=request.headers.get("user-agent"))


async def current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if authorization is None:
        raise UnauthorizedError("unauthorized", "Authentication required")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("unauthorized", "Authentication required")
    settings: Settings = request.app.state.settings
    try:
        claims = decode_access_token(token, settings.jwt_secret)
        user_id = UUID(claims.sub)
    except (InvalidAccessToken, ValueError) as exc:
        raise UnauthorizedError("unauthorized", "Invalid access token") from exc
    access: UserAccess | None = await get_user_access(session, user_id)
    if access is None or not access.user.is_active:
        raise UnauthorizedError("unauthorized", "Invalid access token")
    return CurrentUser(
        id=access.user.id,
        email=access.user.email,
        display_name=access.user.display_name,
        timezone=access.user.timezone,
        roles=access.roles,
        permissions=access.permissions,
    )


def require(permission: str) -> Callable[..., Coroutine[Any, Any, CurrentUser]]:
    async def enforce_permission(
        user: Annotated[CurrentUser, Depends(current_user)],
    ) -> CurrentUser:
        if permission not in user.permissions:
            raise ForbiddenError("permission_denied", "Permission required")
        return user

    return enforce_permission


SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]
RequestContextDep = Annotated[RequestContext, Depends(get_request_context)]
