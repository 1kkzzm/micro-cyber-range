"""Sinh & kiểm tra flag ngẫu nhiên theo từng sandbox (chống chép bài - Step 8).

flag = CR{ hex(HMAC_SHA256(FLAG_SECRET, "<sandbox_id>:<challenge_key>"))[:32] }

- Deterministic: không cần lưu flag vào DB, tính lại được khi verify.
- Mỗi sandbox có flag khác nhau -> nộp flag của bạn khác sẽ SAI. Hơn nữa, có thể
  phát hiện chép bài: digest của flag sai trùng với flag đúng của sandbox khác.
"""

from __future__ import annotations

import hashlib
import hmac

from app.core.config import settings


def generate_flag(sandbox_id: str, challenge_key: str, secret: str | None = None) -> str:
    key = (secret or settings.flag_secret).encode()
    mac = hmac.new(key, f"{sandbox_id}:{challenge_key}".encode(), hashlib.sha256).hexdigest()
    return f"{settings.flag_prefix}{{{mac[:32]}}}"


def verify_flag(sandbox_id: str, challenge_key: str, submitted: str) -> bool:
    expected = generate_flag(sandbox_id, challenge_key)
    return hmac.compare_digest(expected.encode(), submitted.strip().encode())


def digest(value: str) -> str:
    return hashlib.sha256(value.strip().encode()).hexdigest()
