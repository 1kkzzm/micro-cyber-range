"""CRUD Users — MẪU THAM CHIẾU cho các router khác (pattern: schema in/out,
RBAC qua dependency, phân trang limit/offset, 404/409 rõ ràng)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.core.security import hash_password
from app.models import User, UserRole
from app.schemas.common import Page
from app.schemas.user import UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


async def _save_user(db: DbSession, user: User) -> User:
    username, email, user_id = user.username, user.email, user.id
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        conflict = select(User.id).where(or_(User.username == username, User.email == email))
        if user_id is not None:
            conflict = conflict.where(User.id != user_id)
        if await db.scalar(conflict.limit(1)):
            raise HTTPException(status.HTTP_409_CONFLICT, "Username hoặc email đã tồn tại") from exc
        raise
    await db.refresh(user)
    return user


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
        like = f"%{q}%"
        stmt = stmt.where(or_(User.username.ilike(like), User.email.ilike(like)))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.scalars(stmt.order_by(User.created_at, User.id).limit(limit).offset(offset))
    return Page(
        items=[UserOut.model_validate(u) for u in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, db: DbSession, _: AdminUser) -> User:
    user = User(
        username=body.username,
        email=body.email,
        full_name=body.full_name,
        password_hash=await run_in_threadpool(hash_password, body.password),
        role=body.role,
    )
    db.add(user)
    return await _save_user(db, user)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, db: DbSession, current: CurrentUser) -> User:
    if current.role == UserRole.STUDENT and current.id != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Không đủ quyền")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy user")
    return user


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, db: DbSession, admin: AdminUser
) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy user")
    if admin.id == user_id and body.is_active is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Không thể tự vô hiệu hóa chính mình")
    if admin.id == user_id and body.role not in (None, UserRole.ADMIN):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Không thể tự hạ quyền quản trị")
    data = body.model_dump(exclude_none=True)
    if "password" in data:
        user.password_hash = await run_in_threadpool(hash_password, data.pop("password"))
    for k, v in data.items():
        setattr(user, k, v)
    return await _save_user(db, user)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_user(user_id: uuid.UUID, db: DbSession, admin: AdminUser) -> None:
    """Soft delete (is_active=False) để giữ lịch sử điểm/audit."""
    if admin.id == user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Không thể tự vô hiệu hóa chính mình")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy user")
    user.is_active = False
    await db.commit()
