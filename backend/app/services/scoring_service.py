"""Scoring engine (Step 8): nộp flag, cộng điểm, leaderboard.

Leaderboard được cache trong Redis Sorted Set `lb:<scenario_id>` (ZINCRBY khi cộng
điểm) để GET /scoreboard luôn < 200ms; nguồn sự thật vẫn là bảng `awards`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Sandbox, User
from app.schemas.scoring import Leaderboard, SubmitResult


async def submit_flag(
    db: AsyncSession, *, sandbox: Sandbox, user: User, challenge_key: str, flag: str
) -> SubmitResult:
    # TODO(SEC) [Step 8]:
    #   1. Rate limit: <= 10 lần/phút/sandbox (Redis INCR + EXPIRE) -> 429
    #   2. Tìm Challenge(scenario_id=sandbox.scenario_id, key=challenge_key, type=flag) -> 404
    #   3. correct = flag_service.verify_flag(str(sandbox.id), key, flag)
    #   4. Lưu Submission(submitted_digest=flag_service.digest(flag), is_correct=correct)
    #   5. Nếu correct và chưa có Award(sandbox, challenge): tạo Award(source=FLAG)
    #      -> ZINCRBY lb:<scenario_id> -> publish SCOREBOARD_CHANNEL {"type": "score.updated"}
    #   6. (Chống chép bài) nếu SAI: so digest với flag đúng của các sandbox khác cùng
    #      scenario -> nếu khớp, ghi AuditLog "integrity.flag_shared".
    raise NotImplementedError


async def award_check(db: AsyncSession, *, sandbox_id: uuid.UUID, challenge_id: uuid.UUID) -> bool:
    """Cộng điểm cho check tự động đã PASS (gọi từ worker). Trả True nếu là lần đầu."""
    # TODO(SEC) [Step 8]: giống bước 5 ở trên với source=CHECK; idempotent nhờ UNIQUE.
    raise NotImplementedError


async def leaderboard(
    db: AsyncSession, scenario_id: uuid.UUID | None, limit: int = 50
) -> Leaderboard:
    # TODO(SEC) [Step 8]: SELECT user_id, SUM(points), COUNT(*), MAX(awarded_at)
    #   FROM awards JOIN sandboxes ... GROUP BY user_id ORDER BY sum DESC, max ASC
    #   (hòa điểm: ai đạt trước xếp trên)
    raise NotImplementedError
