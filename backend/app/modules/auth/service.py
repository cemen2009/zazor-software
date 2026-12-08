import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.deps import RequestContext
from app.errors import BadRequestError, ConflictError, ForbiddenError, UnauthorizedError
from app.modules.audit.service import record
from app.modules.auth import repo
from app.modules.auth.models import RefreshToken
from app.modules.auth.repo import UserAccess
from app.modules.auth.schemas import AuthResponse, MeResponse
from app.modules.settings.repo import get_or_create_settings
from app.modules.users.models import User
from app.security import (
    create_access_token,
    dummy_password_hash,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    password_needs_rehash,
    verify_password,
)


@dataclass(frozen=True)
class AuthResult:
    response: AuthResponse
    refresh_token: str
    refresh_token_id: UUID


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _validate_password(password: str, email: str) -> None:
    if not 10 <= len(password) <= 128:
        raise BadRequestError("invalid_password", "Password must be 10 to 128 characters")
    if password.casefold() == email.casefold():
        raise BadRequestError("invalid_password", "Password must not equal email")


def _me_response(access: UserAccess) -> MeResponse:
    user = access.user
    return MeResponse(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        timezone=user.timezone,
        roles=list(access.roles),
        permissions=list(access.permissions),
    )


async def _issue_tokens(
    session: AsyncSession,
    user: User,
    settings: Settings,
    request_context: RequestContext,
    family_id: UUID | None = None,
) -> AuthResult:
    access = await repo.get_user_access(session, user.id)
    if access is None:
        raise RuntimeError("Cannot issue tokens for a missing user")
    current_time = datetime.now(UTC)
    refresh_token = generate_refresh_token()
    refresh_record = RefreshToken(
        user_id=user.id,
        family_id=family_id or uuid4(),
        token_hash=hash_refresh_token(refresh_token),
        expires_at=current_time + timedelta(days=settings.refresh_ttl_days),
        user_agent=request_context.user_agent,
        ip=request_context.ip,
    )
    await repo.insert_refresh_token(session, refresh_record)
    return AuthResult(
        response=AuthResponse(
            access_token=create_access_token(
                str(user.id),
                settings.jwt_secret,
                settings.access_ttl_min,
                now=current_time,
            ),
            expires_in=settings.access_ttl_min * 60,
            user=_me_response(access),
        ),
        refresh_token=refresh_token,
        refresh_token_id=refresh_record.id,
    )


async def register(
    session: AsyncSession,
    settings: Settings,
    email: str,
    password: str,
    display_name: str | None,
    request_context: RequestContext,
) -> AuthResult:
    # TODO(auth): add email verification (send verification token, set email_verified_at, restrict unverified accounts)
    if not settings.registration_enabled:
        raise ForbiddenError("registration_disabled", "Registration is disabled")
    normalized_email = _normalize_email(email)
    reserved_email = (
        _normalize_email(settings.superadmin_email) if settings.superadmin_email else None
    )
    if normalized_email == reserved_email:
        raise ConflictError("email_exists", "An account with this email already exists")
    _validate_password(password, normalized_email)
    if await repo.get_user_by_email(session, normalized_email) is not None:
        raise ConflictError("email_exists", "An account with this email already exists")
    password_hash = await hash_password(password)
    user = User(
        email=normalized_email,
        password_hash=password_hash,
        display_name=display_name,
        timezone=settings.default_timezone,
        is_active=True,
    )
    try:
        await repo.insert_user(session, user)
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("email_exists", "An account with this email already exists") from exc
    role = await repo.get_role(session, "user")
    if role is None:
        raise RuntimeError("RBAC catalog has not been seeded")
    await repo.assign_role(session, user.id, role.id)
    await get_or_create_settings(session, user.id)
    result = await _issue_tokens(session, user, settings, request_context)
    record(session, actor=user.id, action="auth.register", request_context=request_context)
    await session.commit()
    return result


async def login(
    session: AsyncSession,
    settings: Settings,
    email: str,
    password: str,
    request_context: RequestContext,
) -> AuthResult:
    # TODO(auth): extend authentication — TOTP 2FA (pyotp) mandatory for superadmin, password reset flow, invite-only onboarding, credential policy hardening
    user = await repo.get_user_by_email(session, _normalize_email(email))
    encoded_hash = user.password_hash if user is not None else await dummy_password_hash()
    password_is_valid = await verify_password(password, encoded_hash)
    if user is None or not user.is_active or not password_is_valid:
        email_hash = hashlib.sha256(_normalize_email(email).encode("utf-8")).hexdigest()
        record(
            session,
            actor=user.id if user is not None else None,
            action="auth.login.failure",
            meta={"emailHash": email_hash},
            request_context=request_context,
        )
        await session.commit()
        raise UnauthorizedError("invalid_credentials", "Invalid email or password")
    if await password_needs_rehash(user.password_hash):
        user.password_hash = await hash_password(password)
    user.last_login_at = datetime.now(UTC)
    result = await _issue_tokens(session, user, settings, request_context)
    record(session, actor=user.id, action="auth.login.success", request_context=request_context)
    await session.commit()
    return result


async def refresh(
    session: AsyncSession,
    settings: Settings,
    raw_token: str,
    request_context: RequestContext,
) -> AuthResult:
    now = datetime.now(UTC)
    token = await repo.get_refresh_token(session, hash_refresh_token(raw_token), for_update=True)
    if token is None:
        raise UnauthorizedError("invalid_refresh_token", "Invalid refresh token")
    if token.revoked_at is not None:
        await repo.revoke_token_family(session, token.family_id, now)
        record(
            session,
            actor=token.user_id,
            action="auth.refresh_reuse_detected",
            target_type="refresh_token",
            target_id=str(token.id),
            request_context=request_context,
        )
        await session.commit()
        raise UnauthorizedError("invalid_refresh_token", "Invalid refresh token")
    if token.expires_at <= now:
        await repo.revoke_token_family(session, token.family_id, now)
        await session.commit()
        raise UnauthorizedError("invalid_refresh_token", "Invalid refresh token")
    user = await repo.get_user_by_id(session, token.user_id)
    if user is None or not user.is_active:
        await repo.revoke_token_family(session, token.family_id, now)
        await session.commit()
        raise UnauthorizedError("invalid_refresh_token", "Invalid refresh token")
    token.revoked_at = now
    result = await _issue_tokens(
        session,
        user,
        settings,
        request_context,
        family_id=token.family_id,
    )
    token.replaced_by = result.refresh_token_id
    await session.commit()
    return result


async def logout(
    session: AsyncSession,
    raw_token: str | None,
    request_context: RequestContext,
) -> None:
    token = (
        await repo.get_refresh_token(session, hash_refresh_token(raw_token), for_update=True)
        if raw_token is not None
        else None
    )
    if token is not None:
        await repo.revoke_token_family(session, token.family_id, datetime.now(UTC))
    record(
        session,
        actor=token.user_id if token is not None else None,
        action="auth.logout",
        target_type="refresh_token" if token is not None else None,
        target_id=str(token.id) if token is not None else None,
        request_context=request_context,
    )
    await session.commit()


async def change_password(
    session: AsyncSession,
    user_id: UUID,
    current_password: str,
    new_password: str,
    current_refresh_token: str | None,
    request_context: RequestContext,
) -> None:
    user = await repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("unauthorized", "Authentication required")
    if not await verify_password(current_password, user.password_hash):
        raise UnauthorizedError("invalid_credentials", "Invalid current password")
    _validate_password(new_password, user.email)
    keep_family_id: UUID | None = None
    if current_refresh_token is not None:
        token = await repo.get_refresh_token(
            session,
            hash_refresh_token(current_refresh_token),
            for_update=True,
        )
        if token is not None and token.user_id == user.id and token.revoked_at is None:
            keep_family_id = token.family_id
    user.password_hash = await hash_password(new_password)
    await repo.revoke_other_sessions(session, user.id, keep_family_id, datetime.now(UTC))
    record(
        session,
        actor=user.id,
        action="auth.password_changed",
        request_context=request_context,
    )
    await session.commit()
