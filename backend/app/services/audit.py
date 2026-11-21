"""Ghi audit log (bảng `audit_logs`).

Chỉ ghi metadata cần cho truy vết: ai, làm gì, trên đối tượng nào. Không bao giờ ghi mật khẩu,
JWT, WS ticket hay nội dung terminal.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def record(
    db: AsyncSession,
    *,
    action: str,
    user_id: uuid.UUID | None = None,
    target_type: str = "",
    target_id: str = "",
    detail: dict[str, Any] | None = None,
) -> None:
    """Thêm một bản ghi vào session; người gọi chịu trách nhiệm `commit`."""
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=detail or {},
        )
    )
