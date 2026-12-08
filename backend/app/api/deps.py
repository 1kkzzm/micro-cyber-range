"""Dependency dùng chung: DB session, user hiện tại, RBAC."""

from __future__ import annotations

import uuid
from typing import Annotated, NoReturn

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_token
from app.db.session import get_db
from app.models import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.api_prefix}/auth/token")

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(db: DbSession, token: str = Depends(oauth2_scheme)) -> User:
    cred_exc = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Token không hợp lệ hoặc đã hết hạn",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token, "access")
        user_id = uuid.UUID(payload["sub"])
        tv = payload.get("tv", 0)
        if type(tv) is not int:
            raise cred_exc
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise cred_exc from exc
    user = await db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != tv:
        raise cred_exc
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole):
    """Dùng: `user: User = Depends(require_roles(UserRole.ADMIN))`."""

    async def _checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Không đủ quyền")
        return user

    return _checker


AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.INSTRUCTOR))]


def todo(step: str, owner: str, what: str) -> NoReturn:
    """Stub cho endpoint chưa làm: trả 501 nhưng vẫn xuất hiện đầy đủ trong OpenAPI."""
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"TODO({owner}) [{step}]: {what}")
