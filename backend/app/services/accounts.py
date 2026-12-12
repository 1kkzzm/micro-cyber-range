"""Account creation shared by classroom registration and the admin form."""

import sqlite3
import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password_async
from app.models import User, UserRole
from app.schemas.user import StudentRegistration, UserCreate
from app.services import audit


async def commit_user(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23505" or (
            getattr(exc.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE
        ):
            raise HTTPException(409, "Username hoặc email đã tồn tại") from exc
        raise


async def create(
    db: AsyncSession, body: StudentRegistration, *, admin_id: uuid.UUID | None = None
) -> User:
    role = body.role if admin_id is not None and isinstance(body, UserCreate) else UserRole.STUDENT
    user = User(
        id=uuid.uuid4(),
        username=body.username,
        email=body.email,
        full_name=body.full_name.strip(),
        password_hash=await hash_password_async(body.password),
        role=role,
    )
    db.add(user)
    audit.record(
        db,
        action="user.create" if admin_id else "user.register",
        user_id=admin_id,
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "role": role.value},
    )
    # The unique indexes arbitrate concurrent sign-ups in the same transaction as the audit.
    await commit_user(db)
    return user
