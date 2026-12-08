import asyncio
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr
from starlette.concurrency import run_in_threadpool

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
_dummy_hash_lock = asyncio.Lock()
_dummy_hash: str | None = None


@dataclass(frozen=True)
class AccessTokenClaims:
    sub: str
    iat: int
    exp: int
    jti: str


class InvalidAccessToken(ValueError):
    pass


def _secret_value(secret: str | SecretStr) -> str:
    if isinstance(secret, SecretStr):
        return secret.get_secret_value()
    return secret


async def hash_password(password: str) -> str:
    return await run_in_threadpool(_password_hasher.hash, password)


async def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        return await run_in_threadpool(_password_hasher.verify, encoded_hash, password)
    except (InvalidHashError, VerificationError):
        return False


async def password_needs_rehash(encoded_hash: str) -> bool:
    return await run_in_threadpool(_password_hasher.check_needs_rehash, encoded_hash)


async def dummy_password_hash() -> str:
    global _dummy_hash
    if _dummy_hash is not None:
        return _dummy_hash
    async with _dummy_hash_lock:
        if _dummy_hash is None:
            _dummy_hash = await hash_password(secrets.token_urlsafe(32))
    return _dummy_hash


def create_access_token(
    subject: str,
    secret: str | SecretStr,
    ttl_minutes: int,
    *,
    now: datetime | None = None,
) -> str:
    current_time = now or datetime.now(UTC)
    issued_at = int(current_time.timestamp())
    expires_at = int((current_time + timedelta(minutes=ttl_minutes)).timestamp())
    payload = {
        "sub": subject,
        "iat": issued_at,
        "exp": expires_at,
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, _secret_value(secret), algorithm="HS256")


def decode_access_token(token: str, secret: str | SecretStr) -> AccessTokenClaims:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            _secret_value(secret),
            algorithms=["HS256"],
            options={"require": ["sub", "iat", "exp", "jti"]},
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidAccessToken("Invalid access token") from exc

    subject = payload.get("sub")
    issued_at = payload.get("iat")
    expires_at = payload.get("exp")
    token_id = payload.get("jti")
    if (
        not isinstance(subject, str)
        or not isinstance(issued_at, int)
        or not isinstance(expires_at, int)
        or not isinstance(token_id, str)
    ):
        raise InvalidAccessToken("Invalid access token claims")
    return AccessTokenClaims(sub=subject, iat=issued_at, exp=expires_at, jti=token_id)


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_compare(left: str, right: str) -> bool:
    return hmac.compare_digest(left, right)
