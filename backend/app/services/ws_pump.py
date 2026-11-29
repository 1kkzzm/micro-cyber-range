"""Chạy nhiều chiều dữ liệu của một WebSocket và dừng tất cả khi một chiều kết thúc.

Mỗi phiên WS có ít nhất hai việc chạy song song, ví dụ "Redis -> client" và "client -> server".
Khi một việc kết thúc (client ngắt, Redis lỗi, shell thoát), việc còn lại phải bị hủy và
**chờ hủy xong**, để `finally` bên trong nó (unsubscribe, đóng socket Docker) chạy trước khi
handler trả về. Chỉ gọi `task.cancel()` mà không await thì phần dọn dẹp chạy lúc nào không biết
và lỗi của nó bị nuốt mất.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any


async def pump(*coros: Coroutine[Any, Any, Any]) -> BaseException | None:
    """Chạy các coroutine song song tới khi một cái kết thúc, hủy và chờ những cái còn lại.

    Trả về exception của coroutine kết thúc trước (None nếu nó kết thúc bình thường), để
    handler chọn close code. Nếu chính `pump` bị hủy, mọi task con cũng bị hủy trước khi
    CancelledError lan ra ngoài.
    """
    tasks = [asyncio.create_task(c) for c in coros]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    for t in done:
        if not t.cancelled() and t.exception() is not None:
            return t.exception()
    return None
