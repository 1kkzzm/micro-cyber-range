"""FastAPI application factory.

Chạy dev:   uv run uvicorn app.main:app --reload --app-dir backend
Swagger UI: http://localhost:8000/docs   |   OpenAPI JSON: /openapi.json
"""

from __future__ import annotations

import re
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.router import api_router
from app.api.ws.routes import router as ws_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models import User, UserRole

log = structlog.get_logger()
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class RequestIdMiddleware:
    """Attach a bounded X-Request-ID header and structlog contextvar per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        req_id = None
        for name, value in scope.get("headers", ()):
            if name == b"x-request-id":
                candidate = value.decode("latin1", errors="ignore").strip()
                if _REQUEST_ID_RE.fullmatch(candidate):
                    req_id = candidate
                break
        if req_id is None:
            req_id = uuid.uuid4().hex

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = req_id
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=req_id):
            await self.app(scope, receive, send_with_request_id)


TAGS = [
    {"name": "auth", "description": "Đăng nhập, JWT, WS ticket"},
    {"name": "users", "description": "Quản lý tài khoản (Admin)"},
    {"name": "scenarios", "description": "Bài lab / topology YAML (Instructor)"},
    {"name": "assignments", "description": "Giao bài cho sinh viên"},
    {"name": "sandboxes", "description": "Vòng đời sandbox & node"},
    {"name": "attacks & traffic", "description": "Attack injection, traffic, IDS alerts"},
    {"name": "scoring", "description": "Flag, check tự động, leaderboard"},
    {"name": "admin", "description": "Vận hành hệ thống"},
    {"name": "health", "description": "Probe"},
]


async def bootstrap_admin() -> None:
    """Tạo admin đầu tiên nếu DB chưa có user nào và có CR_BOOTSTRAP_ADMIN_PASSWORD."""
    if not settings.bootstrap_admin_password:
        return
    async with AsyncSessionLocal() as db:
        if await db.scalar(select(func.count()).select_from(User)):
            return
        db.add(
            User(
                username=settings.bootstrap_admin_username,
                email=f"{settings.bootstrap_admin_username}@cyberrange.local",
                full_name="Administrator",
                password_hash=hash_password(settings.bootstrap_admin_password),
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
        log.info("bootstrap_admin_created", username=settings.bootstrap_admin_username)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    if not settings.is_test:
        await bootstrap_admin()
    yield


def create_app() -> FastAPI:
    docs_url = "/docs" if settings.docs_exposed else None
    redoc_url = "/redoc" if settings.docs_exposed else None
    openapi_url = "/openapi.json" if settings.docs_exposed else None
    app = FastAPI(
        title=f"{settings.project_name} API",
        version="0.1.0",
        description="REST + WebSocket API cho nền tảng Cyber Range (đồ án Mạng máy tính).",
        openapi_tags=TAGS,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["ETag", "Location", "X-Request-ID"],
    )
    app.add_middleware(RequestIdMiddleware)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Form validation must never echo a submitted password, even for invalid bodies.
        if request.url.path.startswith(
            (f"{settings.api_prefix}/auth/", f"{settings.api_prefix}/users")
        ):
            fields = ("loc", "msg", "type")
            errors = [{key: error[key] for key in fields} for error in exc.errors()]
            return JSONResponse({"detail": errors}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    app.include_router(api_router, prefix=settings.api_prefix)
    app.include_router(ws_router)
    return app


app = create_app()
