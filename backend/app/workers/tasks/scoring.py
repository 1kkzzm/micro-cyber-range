"""Service state checker (Step 8): chạy CheckSpec định kỳ cho mọi sandbox RUNNING."""

from __future__ import annotations

from app.workers.celery_app import celery_app


@celery_app.task
def run_checks_all() -> int:
    # TODO(BE): SELECT id FROM sandboxes WHERE status='running' -> run_checks.delay(id) mỗi cái.
    #   Dùng Redis lock "checks:<sid>" (SET NX EX 30) để không chạy chồng.
    raise NotImplementedError


@celery_app.task
def run_checks(sandbox_id: str) -> list[dict]:
    # TODO(BE+SEC) [Step 8]:
    #   for ch in challenges(type=check) chưa có Award:
    #       plan = checks.plan_check(CheckSpec(**ch.spec["check"]))
    #       res  = runtime.exec(container(plan.node), ["sh", "-c", plan.command], timeout=5)
    #       passed = checks.evaluate(plan, res.exit_code, res.output)
    #       lưu CheckResult; nếu passed -> award (source=CHECK) -> publish score.updated
    #   publish {"type": "check.result", "challenge": key, "passed": ...} lên sandbox channel
    raise NotImplementedError
