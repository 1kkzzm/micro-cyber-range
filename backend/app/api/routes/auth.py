"""Đăng nhập, refresh, logout, WS ticket.

Phiên đăng nhập (docs/08 T8b, T13):
- Access token (30 phút) trả trong body; SPA chỉ giữ trong memory.
- Refresh token (7 ngày) chỉ nằm trong cookie `cr_refresh`: HttpOnly (JS không đọc được),
  SameSite=Strict (trình duyệt không gửi kèm request từ site khác), Path=/api/v1/auth (chỉ gửi
  tới các endpoint auth), Secure khi chạy HTTPS.
- Mỗi refresh token dùng được một lần (rotation, `services/refresh_tokens.py`).
"""

from __future__ import annotations

import uuid
from typing import Annotated

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.security import create_token, decode_token, hash_password_async, verify_password_async
from app.models import User
from app.schemas.auth import AccessToken, LoginRequest, WsTicket
from app.schemas.user import UserOut
from app.services import audit, refresh_tokens
from app.services import ws_ticket as tickets

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "cr_refresh"
REFRESH_COOKIE_PATH = f"{settings.api_prefix}/auth"
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _client_ip(request: Request) -> str:
    """IP client: Nginx đặt X-Forwarded-For; gọi thẳng API (dev) thì lấy IP kết nối."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Nginx nối $remote_addr vào cuối chuỗi; lấy phần tử cuối để tránh client giả mạo đầu chuỗi.
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.client.host if request.client else ""


def _is_https(request: Request) -> bool:
    """Request gốc của browser có đi bằng HTTPS không (Nginx đặt X-Forwarded-Proto)."""
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def _cookie_options(request: Request) -> dict:
    return {
        "path": REFRESH_COOKIE_PATH,
        "httponly": True,
        "samesite": "strict",
        "secure": _is_https(request),
    }


async def _authenticate(db: DbSession, request: Request, username: str, password: str) -> User:
    user = await db.scalar(select(User).where(User.username == username))
    ok = False
    # ponytail: one retry covers a concurrent rehash. Repeated changes require a fresh login.
    for _ in range(2):
        if user is None or not user.is_active:
            break
        password_hash = user.password_hash
        await db.commit()  # Release the connection during password verification.
        if not await verify_password_async(password, password_hash):
            break
        upgraded = await hash_password_async(password) if password_hash.startswith("$2") else None
        user = await db.get(
            User, user.id, populate_existing=True, with_for_update=upgraded is not None
        )
        if user is not None and user.is_active and user.password_hash == password_hash:
            if upgraded is not None:
                user.password_hash = upgraded
            ok = True
            break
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


def _start_session(user: User, request: Request, response: Response) -> AccessToken:
    """Cấp access token (body) và refresh token mới (cookie HttpOnly)."""
    response.set_cookie(
        REFRESH_COOKIE,
        create_token(str(user.id), user.role.value, "refresh"),
        max_age=settings.refresh_token_days * 24 * 3600,
        **_cookie_options(request),
    )
    return AccessToken(
        access_token=create_token(str(user.id), user.role.value, "access"),
        expires_in=settings.access_token_minutes * 60,
    )


@router.post("/login", response_model=AccessToken, summary="Đăng nhập (JSON) cho SPA")
async def login(
    body: LoginRequest, request: Request, response: Response, db: DbSession
) -> AccessToken:
    user = await _authenticate(db, request, body.username, body.password)
    return _start_session(user, request, response)


@router.post("/token", response_model=AccessToken, summary="Đăng nhập (form) cho Swagger UI")
async def token(
    request: Request,
    response: Response,
    db: DbSession,
    form: OAuth2PasswordRequestForm = Depends(),
) -> AccessToken:
    user = await _authenticate(db, request, form.username, form.password)
    return _start_session(user, request, response)


@router.post(
    "/refresh", response_model=AccessToken, summary="Đổi refresh cookie lấy access token mới"
)
async def refresh(
    request: Request, response: Response, db: DbSession, refresh_cookie: RefreshCookie = None
) -> AccessToken:
    """Đọc refresh token từ cookie; mỗi token dùng được một lần (rotation), dùng lại thì 401."""
    if not refresh_cookie:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Chưa đăng nhập")
    try:
        payload = decode_token(refresh_cookie, "refresh")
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
        # DB chưa xác nhận thu hồi: không cấp token mới, client có thể thử lại (ADR 0008).
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Không kiểm tra được refresh token, thử lại sau"
        ) from exc
    if not first_use:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Refresh token đã được dùng hoặc không còn hợp lệ"
        )
    return _start_session(user, request, response)


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Đăng xuất: thu hồi refresh cookie"
)
async def logout(request: Request, db: DbSession, refresh_cookie: RefreshCookie = None) -> Response:
    """Đánh dấu refresh token hiện tại là đã dùng rồi xóa cookie. Luôn trả 204.

    Access token vẫn hợp lệ tới khi hết hạn (tối đa 30 phút); SPA xóa nó khỏi memory.
    """
    if refresh_cookie:
        try:
            await refresh_tokens.mark_used(db, decode_token(refresh_cookie, "refresh"))
        except (jwt.PyJWTError, KeyError, TypeError, SQLAlchemyError):
            pass  # Giữ hợp đồng C12: vẫn xóa cookie nếu token sai hoặc DB lỗi (xem ADR 0008).
    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    resp.delete_cookie(REFRESH_COOKIE, **_cookie_options(request))
    return resp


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
