"""FastAPI application factory.

Chạy dev:   uv run uvicorn app.main:app --reload --app-dir backend
Swagger UI: http://localhost:8000/docs   |   OpenAPI JSON: /openapi.json
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.api.router import api_router
from app.api.ws.routes import router as ws_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models import User, UserRole

log = structlog.get_logger()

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
    app = FastAPI(
        title=f"{settings.project_name} API",
        version="0.1.0",
        description="REST + WebSocket API cho nền tảng Cyber Range (đồ án Mạng máy tính).",
        openapi_tags=TAGS,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["ETag", "Location"],
    )
    app.include_router(api_router, prefix=settings.api_prefix)
    app.include_router(ws_router)
    return app


app = create_app()
