"""Đăng nhập, refresh, logout, WS ticket.

Phiên đăng nhập (docs/08 T8b, T13):
- Access token (30 phút) trả trong body; SPA chỉ giữ trong memory.
- Refresh token (7 ngày) chỉ nằm trong cookie `cr_refresh`: HttpOnly (JS không đọc được),
  SameSite=Strict (trình duyệt không gửi kèm request từ site khác), Path=/api/v1/auth (chỉ gửi
  tới các endpoint auth), Secure khi chạy HTTPS.
- Mỗi refresh token dùng được một lần (rotation, `services/refresh_tokens.py`).
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import uuid
from typing import Annotated

import jwt
import structlog
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.security import (
    create_token,
    decode_token,
    hash_password,
    hash_password_async,
    verify_password_async,
)
from app.models import User
from app.schemas.auth import AccessToken, ChangePasswordRequest, LoginRequest, WsTicket
from app.schemas.user import RegistrationReceipt, StudentRegistration, UserOut
from app.services import accounts, audit, event_bus, refresh_tokens
from app.services import ws_ticket as tickets

router = APIRouter(prefix="/auth", tags=["auth"])
log = structlog.get_logger()

REFRESH_COOKIE = "cr_refresh"
REFRESH_COOKIE_PATH = f"{settings.api_prefix}/auth"
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]
_DUMMY_HASH = hash_password("dummy-timing-guard")


def _parse_ip(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        return None


def _client_ip(request: Request) -> str:
    """IP client: ưu tiên CF-Connecting-IP (khi tin cậy tunnel) -> phần tử cuối X-Forwarded-For -> socket."""
    if settings.trust_cloudflare_headers:
        cf_ip = _parse_ip(request.headers.get("cf-connecting-ip"))
        if cf_ip is not None:
            return cf_ip
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Nginx nối $remote_addr vào cuối chuỗi; lấy phần tử cuối để tránh client giả mạo đầu chuỗi.
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return _parse_ip(parts[-1]) or parts[-1][:64]
    return request.client.host if request.client and request.client.host else "unknown"


def _account_rl_key(ip: str, username: str) -> str:
    digest = hashlib.sha256(username.strip().lower().encode()).hexdigest()[:24]
    return f"auth:rl:acct:{ip}:{digest}"


async def _sliding_window_allow(client, key: str, limit: int, window_s: int) -> bool:
    """Atomic sliding-window counter via Redis pipeline (tương thích FakeAsyncRedis không có Lua)."""
    window_ms = window_s * 1000
    member = uuid.uuid4().hex
    seconds, micros = await client.time()
    now_ms = int(seconds) * 1000 + int(micros) // 1000
    async with client.pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(key, "-inf", now_ms - window_ms)
        pipe.zcard(key)
        pipe.zadd(key, {member: now_ms})
        pipe.pexpire(key, window_ms)
        results = await pipe.execute()
    current_count = int(results[1])
    if current_count >= limit:
        # Không giữ bản ghi vượt ngưỡng trong window.
        await client.zrem(key, member)
        return False
    return True


async def _enforce_login_rate_limit(ip: str, username: str) -> None:
    window = settings.auth_rate_limit_window_seconds
    try:
        async with asyncio.timeout(1.0):
            client = event_bus.get_async_redis()
            if not await _sliding_window_allow(
                client, f"auth:rl:ip:{ip}", settings.auth_rate_limit_ip, window
            ):
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Quá nhiều lần đăng nhập từ địa chỉ này, thử lại sau",
                    headers={"Retry-After": str(window)},
                )
            if not await _sliding_window_allow(
                client, _account_rl_key(ip, username), settings.auth_rate_limit_account, window
            ):
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Quá nhiều lần đăng nhập thất bại cho tài khoản này, thử lại sau",
                    headers={"Retry-After": str(window)},
                )
    except (RedisError, RuntimeError, TimeoutError) as exc:
        # Fail-open khi Redis gián đoạn để tránh khóa toàn bộ hệ thống (verify_c2_redis_restart).
        log.warning("auth_rate_limit_unavailable", error_type=type(exc).__name__)


async def _clear_account_rate_limit(ip: str, username: str) -> None:
    try:
        async with asyncio.timeout(1.0):
            await event_bus.get_async_redis().delete(_account_rl_key(ip, username))
    except (RedisError, RuntimeError, TimeoutError):
        pass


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


@router.post(
    "/register",
    status_code=201,
    response_model=RegistrationReceipt,
    responses={
        409: {"description": "Account already exists"},
        429: {"description": "Too many registrations"},
        503: {"description": "Registration temporarily unavailable"},
    },
)
async def register(body: StudentRegistration, request: Request, db: DbSession):
    """Create a student account without granting any classroom assignments."""
    window = 60
    try:
        async with asyncio.timeout(1.0):
            allowed = await _sliding_window_allow(
                event_bus.get_async_redis(), f"auth:rl:register:{_client_ip(request)}", 20, window
            )
    except (RedisError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(503, "Registration is temporarily unavailable.") from exc
    if not allowed:
        raise HTTPException(
            429, "Please try again in a minute.", headers={"Retry-After": str(window)}
        )
    user = await accounts.create(db, body)
    return RegistrationReceipt(username=user.username)


async def _authenticate(db: DbSession, request: Request, username: str, password: str) -> User:
    ip = _client_ip(request)
    await _enforce_login_rate_limit(ip, username)
    user = await db.scalar(select(User).where(User.username == username))
    ok = False
    verified_once = False
    # ponytail: one retry covers a concurrent rehash. Repeated changes require a fresh login.
    for _ in range(2):
        if user is None or not user.is_active:
            await db.commit()
            if not verified_once:
                await verify_password_async(password, _DUMMY_HASH)
                verified_once = True
            break
        password_hash = user.password_hash
        await db.commit()  # Release the connection during password verification.
        verified_once = True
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
    detail = {"username": username[:50], "ip": ip}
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
    await _clear_account_rate_limit(ip, username)
    return user


def _start_session(user: User, request: Request, response: Response) -> AccessToken:
    """Cấp access token (body) và refresh token mới (cookie HttpOnly)."""
    response.set_cookie(
        REFRESH_COOKIE,
        create_token(str(user.id), user.role.value, "refresh", token_version=user.token_version),
        max_age=settings.refresh_token_days * 24 * 3600,
        **_cookie_options(request),
    )
    return AccessToken(
        access_token=create_token(
            str(user.id), user.role.value, "access", token_version=user.token_version
        ),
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
    if not (1 <= len(form.username) <= 128) or not (1 <= len(form.password) <= 1024):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Username phải từ 1–128 ký tự và mật khẩu từ 1–1024 ký tự",
        )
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
        tv = payload.get("tv", 0)
        if user is None or not user.is_active or type(tv) is not int or user.token_version != tv:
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


@router.post(
    "/change-password",
    response_model=AccessToken,
    summary="Đổi mật khẩu tài khoản hiện tại và xoay phiên đăng nhập",
)
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    db: DbSession,
    current_user: CurrentUser,
) -> AccessToken:
    ip = _client_ip(request)
    await _enforce_login_rate_limit(ip, current_user.username)
    current_hash = current_user.password_hash
    expected_tv = current_user.token_version
    user_id = current_user.id
    username = current_user.username
    await db.commit()  # Release connection while verifying/hashing Argon2id.

    if not await verify_password_async(body.current_password, current_hash):
        audit.record(
            db,
            action="auth.password_change_failed",
            user_id=user_id,
            detail={"username": username[:50], "ip": ip},
        )
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Mật khẩu hiện tại không đúng")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mật khẩu mới phải khác mật khẩu hiện tại")

    new_hash = await hash_password_async(body.new_password)
    user = await db.get(User, user_id, populate_existing=True, with_for_update=True)
    if user is None or not user.is_active or user.token_version != expected_tv:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Phiên đăng nhập đã hết hiệu lực")
    user.password_hash = new_hash
    user.token_version += 1
    audit.record(
        db,
        action="auth.password_changed",
        user_id=user.id,
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "ip": ip},
    )
    await db.commit()
    await _clear_account_rate_limit(ip, user.username)
    return _start_session(user, request, response)
