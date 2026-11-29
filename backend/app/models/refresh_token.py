"""Dấu vết refresh token đã dùng; không lưu JWT có thể đem đi xác thực."""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UsedRefreshToken(Base):
    __tablename__ = "used_refresh_tokens"

    jti_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
