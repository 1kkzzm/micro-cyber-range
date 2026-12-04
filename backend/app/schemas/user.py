from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.models.enums import UserRole

from .common import ORMModel


def _bcrypt_length(password: str) -> str:
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Mật khẩu phải có tối đa 72 byte UTF-8")
    return password


Password = Annotated[
    str,
    Field(min_length=8, max_length=72, description="Tối đa 72 byte UTF-8"),
    AfterValidator(_bcrypt_length),
]


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    full_name: str = Field(default="", max_length=120)
    password: Password
    role: UserRole = UserRole.STUDENT


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=120)
    password: Password | None = None
    role: UserRole | None = None
    is_active: bool | None = None


class UserOut(ORMModel):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
