from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2 import PasswordHasher

from app.security import (
    InvalidAccessToken,
    constant_time_compare,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    password_needs_rehash,
    verify_password,
)

JWT_SECRET = "unit-test-secret-has-at-least-32-bytes"


def test_access_token_round_trip_contains_only_required_claims() -> None:
    token = create_access_token("user-123", JWT_SECRET, 15)

    claims = decode_access_token(token, JWT_SECRET)
    payload = jwt.decode(token, options={"verify_signature": False})

    assert claims.sub == "user-123"
    assert set(payload) == {"sub", "iat", "exp", "jti"}


def test_expired_access_token_is_rejected() -> None:
    token = create_access_token("user-123", JWT_SECRET, -1)

    with pytest.raises(InvalidAccessToken):
        decode_access_token(token, JWT_SECRET)


def test_tampered_access_token_is_rejected() -> None:
    token = create_access_token("user-123", JWT_SECRET, 15)
    replacement = "A" if token[-1] != "A" else "B"

    with pytest.raises(InvalidAccessToken):
        decode_access_token(token[:-1] + replacement, JWT_SECRET)


def test_wrong_secret_is_rejected() -> None:
    token = create_access_token("user-123", JWT_SECRET, 15)

    with pytest.raises(InvalidAccessToken):
        decode_access_token(token, "different-unit-test-secret-has-32-bytes")


@pytest.mark.asyncio
async def test_password_hash_verify_and_rehash() -> None:
    encoded_hash = await hash_password("correct horse battery staple")
    old_hash = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1).hash("old-password")

    assert await verify_password("correct horse battery staple", encoded_hash)
    assert not await verify_password("incorrect password", encoded_hash)
    assert not await verify_password("password", "not-an-argon2-hash")
    assert not await password_needs_rehash(encoded_hash)
    assert await password_needs_rehash(old_hash)


def test_refresh_tokens_are_random_hashed_and_compared_in_constant_time() -> None:
    first = generate_refresh_token()
    second = generate_refresh_token()

    assert first != second
    assert len(hash_refresh_token(first)) == 64
    assert constant_time_compare(hash_refresh_token(first), hash_refresh_token(first))
    assert not constant_time_compare(first, second)


def test_access_token_uses_supplied_utc_time() -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    token = create_access_token("user-123", JWT_SECRET, 15, now=now)

    claims = decode_access_token(token, JWT_SECRET)

    assert claims.iat == int(now.timestamp())
    assert claims.exp == int((now + timedelta(minutes=15)).timestamp())
