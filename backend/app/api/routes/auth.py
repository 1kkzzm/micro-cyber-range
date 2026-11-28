from __future__ import annotations

import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.security import create_token, decode_token, verify_password
from app.models import User
from app.schemas.auth import LoginRequest, RefreshRequest, TokenPair, WsTicket
from app.schemas.user import UserOut
from app.services import audit, refresh_tokens
from app.services import ws_ticket as tickets

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    """IP client: Nginx đặt X-Forwarded-For; gọi thẳng API (dev) thì lấy IP kết nối."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Nginx nối $remote_addr vào cuối chuỗi; lấy phần tử cuối để tránh client giả mạo đầu chuỗi.
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.client.host if request.client else ""


async def _authenticate(db: DbSession, request: Request, username: str, password: str) -> User:
    user = await db.scalar(select(User).where(User.username == username))
    ok = user is not None and user.is_active and verify_password(password, user.password_hash)
    detail = {"username": username[:50], "ip": _client_ip(request)}
    if not ok:
        audit.record(
            db,
            action="auth.login_failed",
            user_id=user.id if user is not None else None,
            detail=detail,
        )
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sai tên đăng nhập hoặc mật khẩu")
    audit.record(db, action="auth.login", user_id=user.id, detail=detail)
    await db.commit()
    return user


def _issue(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_token(str(user.id), user.role.value, "access"),
        refresh_token=create_token(str(user.id), user.role.value, "refresh"),
    )


@router.post("/login", response_model=TokenPair, summary="Đăng nhập (JSON) cho SPA")
async def login(body: LoginRequest, request: Request, db: DbSession) -> TokenPair:
    return _issue(await _authenticate(db, request, body.username, body.password))


@router.post("/token", response_model=TokenPair, summary="Đăng nhập (form) cho Swagger UI")
async def token(
    request: Request, db: DbSession, form: OAuth2PasswordRequestForm = Depends()
) -> TokenPair:
    return _issue(await _authenticate(db, request, form.username, form.password))


@router.post("/refresh", response_model=TokenPair, summary="Đổi refresh token lấy cặp mới")
async def refresh(body: RefreshRequest, db: DbSession) -> TokenPair:
    """Mỗi refresh token chỉ dùng được một lần (rotation); dùng lại thì 401."""
    try:
        payload = decode_token(body.refresh_token, "refresh")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token không hợp lệ") from exc
    # Kiểm tra chặt kiểu jti và exp trước khi ghi dấu vết vào DB.
    if (
        not isinstance(payload.get("jti"), str)
        or not payload["jti"]
        or not isinstance(payload.get("exp"), int | float)
        or isinstance(payload.get("exp"), bool)
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token không hợp lệ")
    try:
        user = await db.get(User, user_id)
        if user is None or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tài khoản không khả dụng")
        first_use = await refresh_tokens.mark_used(db, payload)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Không kiểm tra được refresh token, thử lại sau"
        ) from exc
    if not first_use:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Refresh token đã được dùng hoặc không còn hợp lệ"
        )
    return _issue(user)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


@router.post("/ws-ticket", response_model=WsTicket, summary="Vé 1 lần để mở WebSocket")
async def ws_ticket(user: CurrentUser) -> WsTicket:
    try:
        ticket = await tickets.issue(user.id)
    except (RedisError, RuntimeError) as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Không cấp được vé WebSocket, thử lại sau"
        ) from exc
    return WsTicket(ticket=ticket, expires_in=settings.ws_ticket_seconds)
