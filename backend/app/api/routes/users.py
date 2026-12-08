"""CRUD Users — MẪU THAM CHIẾU cho các router khác (pattern: schema in/out,
RBAC qua dependency, phân trang limit/offset, 404/409 rõ ràng)."""

from __future__ import annotations

import sqlite3
import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.core.security import hash_password_async
from app.models import User, UserRole
from app.schemas.common import Page
from app.schemas.user import UserCreate, UserOut, UserUpdate
from app.services import audit

router = APIRouter(prefix="/users", tags=["users"])


async def _commit_user(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23505" or (
            getattr(exc.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE
        ):
            raise HTTPException(409, "Username hoặc email đã tồn tại") from exc
        raise


@router.get("", response_model=Page[UserOut])
async def list_users(
    db: DbSession,
    _: AdminUser,
    role: UserRole | None = None,
    q: str | None = Query(None, description="Tìm theo username/email"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[UserOut]:
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        stmt = stmt.where(
            or_(
                User.username.icontains(q, autoescape=True),
                User.email.icontains(q, autoescape=True),
            )
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.scalars(stmt.order_by(User.created_at, User.id).limit(limit).offset(offset))
    return Page(
        items=[UserOut.model_validate(u) for u in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Username hoặc email đã tồn tại"}},
)
async def create_user(body: UserCreate, db: DbSession, admin: AdminUser) -> User:
    exists = await db.scalar(
        select(User.id).where(or_(User.username == body.username, User.email == body.email))
    )
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "Username hoặc email đã tồn tại")
    user = User(
        id=uuid.uuid4(),
        username=body.username,
        email=body.email,
        full_name=body.full_name,
        password_hash=await hash_password_async(body.password),
        role=body.role,
    )
    db.add(user)
    audit.record(
        db,
        action="user.create",
        user_id=admin.id,
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "role": user.role.value},
    )
    await _commit_user(db)
    await db.refresh(user)
    return user


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, db: DbSession, current: CurrentUser) -> User:
    if current.role == UserRole.STUDENT and current.id != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Không đủ quyền")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy user")
    return user


@router.patch(
    "/{user_id}",
    response_model=UserOut,
    responses={
        400: {"description": "Không thể tự đổi vai trò hoặc vô hiệu hóa chính mình"},
        409: {"description": "Email đã tồn tại"},
    },
)
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, db: DbSession, admin: AdminUser
) -> User:
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    new_hash = await hash_password_async(data.pop("password")) if "password" in data else None
    user = await db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy user")
    if user.id == admin.id and (body.is_active is False or body.role not in (None, UserRole.ADMIN)):
        raise HTTPException(400, "Không thể tự đổi vai trò hoặc vô hiệu hóa chính mình")
    changed_fields: list[str] = []
    invalidate_sessions = False
    if new_hash is not None:
        user.password_hash = new_hash
        changed_fields.append("password")
        invalidate_sessions = True
    for k, v in data.items():
        if getattr(user, k) != v:
            changed_fields.append(k)
            if (k == "role") or (k == "is_active" and v is False):
                invalidate_sessions = True
        setattr(user, k, v)
    if invalidate_sessions:
        user.token_version += 1
    if changed_fields:
        audit.record(
            db,
            action="user.update",
            user_id=admin.id,
            target_type="user",
            target_id=str(user.id),
            detail={"username": user.username, "fields": sorted(changed_fields)},
        )
    await _commit_user(db)
    await db.refresh(user)
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_user(user_id: uuid.UUID, db: DbSession, admin: AdminUser) -> None:
    """Soft delete (is_active=False) để giữ lịch sử điểm/audit."""
    if admin.id == user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Không thể tự vô hiệu hóa chính mình")
    user = await db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy user")
    user.is_active = False
    user.token_version += 1
    audit.record(
        db,
        action="user.deactivate",
        user_id=admin.id,
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username},
    )
    await db.commit()
