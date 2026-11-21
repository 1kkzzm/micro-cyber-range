"""Vé WebSocket dùng một lần (docs/07 §1, docs/08 T8).

Browser không gửi được header `Authorization` khi mở WebSocket, nên SPA đổi access token lấy
một vé ngẫu nhiên rồi truyền qua `?ticket=`. Vé nằm trong Redis với TTL ngắn và bị xóa ngay ở
lần dùng đầu tiên bằng GETDEL (một lệnh nguyên tử), nên URL có lộ ra sau đó cũng vô dụng.
"""

from __future__ import annotations

import secrets
import uuid

from app.core.config import settings
from app.services import event_bus

KEY_PREFIX = "ws:ticket:"
MAX_TICKET_LENGTH = 64  # token_urlsafe(24) dài 32 ký tự; chặn chuỗi dài bất thường từ URL


def _key(ticket: str) -> str:
    return KEY_PREFIX + ticket


async def issue(user_id: uuid.UUID) -> str:
    """Tạo vé mới cho `user_id`, sống `settings.ws_ticket_seconds` giây."""
    ticket = secrets.token_urlsafe(24)
    created = await event_bus.get_async_redis().set(
        _key(ticket), str(user_id), ex=settings.ws_ticket_seconds, nx=True
    )
    if not created:  # NX: không bao giờ ghi đè vé đang tồn tại (trùng 192 bit ngẫu nhiên)
        raise RuntimeError("Trùng WS ticket")
    return ticket


async def consume(ticket: str | None) -> uuid.UUID | None:
    """Đổi vé lấy user_id đúng một lần. Vé sai, hết hạn hoặc đã dùng thì trả None."""
    if not ticket or len(ticket) > MAX_TICKET_LENGTH:
        return None
    value = await event_bus.get_async_redis().getdel(_key(ticket))
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None
