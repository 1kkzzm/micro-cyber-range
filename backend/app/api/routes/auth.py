from __future__ import annotations

import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, todo
from app.core.security import create_token, decode_token, verify_password
from app.models import User
from app.schemas.auth import LoginRequest, RefreshRequest, TokenPair, WsTicket
from app.schemas.user import UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


async def _authenticate(db: DbSession, username: str, password: str) -> User:
    user = await db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sai tên đăng nhập hoặc mật khẩu")
    return user


def _issue(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_token(str(user.id), user.role.value, "access"),
        refresh_token=create_token(str(user.id), user.role.value, "refresh"),
    )


@router.post("/login", response_model=TokenPair, summary="Đăng nhập (JSON) cho SPA")
async def login(body: LoginRequest, db: DbSession) -> TokenPair:
    return _issue(await _authenticate(db, body.username, body.password))


@router.post("/token", response_model=TokenPair, summary="Đăng nhập (form) cho Swagger UI")
async def token(db: DbSession, form: OAuth2PasswordRequestForm = Depends()) -> TokenPair:
    return _issue(await _authenticate(db, form.username, form.password))


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, db: DbSession) -> TokenPair:
    try:
        payload = decode_token(body.refresh_token, "refresh")
        user = await db.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token không hợp lệ") from exc
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tài khoản không khả dụng")
    # TODO(ACCESS): rotate refresh token + blacklist jti cũ trong Redis
    return _issue(user)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


@router.post("/ws-ticket", response_model=WsTicket, summary="Vé 1 lần để mở WebSocket")
async def ws_ticket(user: CurrentUser) -> WsTicket:
    # TODO(ACCESS) [Step 6]: ticket = secrets.token_urlsafe(24);
    #   redis SET ws:ticket:<ticket> <user_id> EX settings.ws_ticket_seconds NX
    #   WS handler: GETDEL ws:ticket:<ticket> -> user_id (dùng 1 lần)
    todo("Step 6", "ACCESS", "cấp WS ticket qua Redis")
