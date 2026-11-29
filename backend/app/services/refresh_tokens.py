"""Thu hồi refresh token bền vững trong PostgreSQL; xem ADR 0008."""

from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsedRefreshToken


async def mark_used(db: AsyncSession, payload: dict[str, Any]) -> bool:
    """Commit trước khi cấp token mới; PK đảm bảo chỉ một request thắng.

    False nếu payload sai/hết hạn/đã dùng. Lỗi DB khác được truyền cho caller.
    """
    jti = payload.get("jti")
    exp = payload.get("exp")
    if (
        not isinstance(jti, str)
        or not jti
        or not isinstance(exp, int | float)
        or isinstance(exp, bool)
    ):
        return False
    try:
        if not math.isfinite(exp):
            return False
        expires_at = datetime.fromtimestamp(exp, UTC)
    except (OverflowError, OSError, ValueError):
        return False
    now = datetime.now(UTC)
    if expires_at <= now:
        return False
    try:
        # Hết hạn thì JWT tự bị từ chối, dấu vết không còn cần thiết.
        await db.execute(delete(UsedRefreshToken).where(UsedRefreshToken.expires_at <= now))
        db.add(
            UsedRefreshToken(
                jti_hash=hashlib.sha256(jti.encode()).hexdigest(), expires_at=expires_at
            )
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return False
    # Ghi DB có thể phải chờ khóa đến khi token hết hạn.
    return expires_at > datetime.now(UTC)
