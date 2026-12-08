"""Hash mật khẩu và cấp JWT access/refresh token."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import bcrypt
import jwt
from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .config import settings

TokenType = Literal["access", "refresh"]
REFRESH_VERSION = 1
# Four concurrent jobs use up to 128 MiB of Argon2id work memory in the 320 MiB API container.
_PASSWORD_WORK = CapacityLimiter(4)
_ARGON2 = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)


def hash_password(password: str) -> str:
    return _ARGON2.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        if password_hash.startswith("$argon2id$"):
            return _ARGON2.verify(password_hash, password)
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except (InvalidHashError, VerificationError, ValueError):
        return False


async def hash_password_async(password: str) -> str:
    return await to_thread.run_sync(hash_password, password, limiter=_PASSWORD_WORK)


async def verify_password_async(password: str, password_hash: str) -> bool:
    return await to_thread.run_sync(
        verify_password, password, password_hash, limiter=_PASSWORD_WORK
    )


def create_token(
    subject: str, role: str, token_type: TokenType = "access", *, token_version: int = 0
) -> str:
    now = datetime.now(UTC)
    ttl = (
        timedelta(minutes=settings.access_token_minutes)
        if token_type == "access"
        else timedelta(days=settings.refresh_token_days)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": token_type,
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
        "tv": token_version,
    }
    if token_type == "refresh":
        payload["refresh_version"] = REFRESH_VERSION
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: TokenType = "access") -> dict[str, Any]:
    """Raises jwt.PyJWTError nếu token sai/hết hạn/không đúng loại."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("Sai loại token")
    # Token cũ chỉ có dấu vết trong Redis, không thể tin cậy sau khi Redis mất dữ liệu.
    if expected_type == "refresh" and (
        type(payload.get("refresh_version")) is not int
        or payload["refresh_version"] != REFRESH_VERSION
    ):
        raise jwt.InvalidTokenError("Refresh token thuộc phiên bản cũ, cần đăng nhập lại")
    return payload
