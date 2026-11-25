"""Xoay refresh token: mỗi refresh token chỉ đổi được cặp token mới đúng một lần.

Mỗi JWT có `jti` ngẫu nhiên. Lần đầu dùng refresh token, ghi `auth:refresh:used:<jti>` vào
Redis bằng `SET NX` với TTL bằng thời gian sống còn lại của token. Lần sau `NX` thất bại, tức
token đã bị dùng (có thể bị đánh cắp), nên từ chối. Sau khi token hết hạn, JWT tự bị từ chối
nên key cũng không cần giữ nữa.

Giới hạn: Redis trong compose tắt persistence. Sau khi Redis khởi động lại, danh sách này mất
và refresh token cũ chưa hết hạn dùng lại được thêm một lần. Xem docs/08.
"""

from __future__ import annotations

import math
import time
from typing import Any

from app.services import event_bus

KEY_PREFIX = "auth:refresh:used:"


async def mark_used(payload: dict[str, Any]) -> bool:
    """True nếu đây là lần đầu dùng token; False nếu đã dùng trước đó.

    Raises `redis.exceptions.RedisError` khi Redis lỗi (route trả 503).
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
    remaining = float(exp) - time.time()
    if remaining <= 0:  # PyJWT đã chặn token hết hạn; giữ phòng trường hợp đồng hồ lệch
        return False
    # Làm tròn lên tối thiểu 1s để token còn < 1s vẫn được ghi vào Redis thay vì int(...) == 0.
    ttl = max(1, math.ceil(remaining))
    created = await event_bus.get_async_redis().set(KEY_PREFIX + jti, "1", ex=ttl, nx=True)
    return bool(created)
