from datetime import timedelta
from uuid import UUID

from app.db.base import utcnow
from app.db.session import sync_session
from app.models import LabOperation, Sandbox, SandboxStatus, Scenario, User, UserRole
from app.services import sandbox_service
from app.workers.tasks import maintenance, provision


def _failed_lab():
    with sync_session() as db:
        owner = User(
            username="recovery",
            email="recovery@test.local",
            password_hash="unused",
            role=UserRole.STUDENT,
        )
        scenario = Scenario(slug="recovery", title="Recovery", topology_yaml="")
        db.add_all([owner, scenario])
        db.flush()
        sandbox = Sandbox(
            scenario_id=scenario.id,
            owner_id=owner.id,
            status=SandboxStatus.ERROR,
            needs_cleanup=True,
            expires_at=utcnow() - timedelta(minutes=1),
        )
        db.add(sandbox)
        db.flush()
        return sandbox.id


async def test_cleanup_failure_retries_and_never_releases_quota_early(monkeypatch):
    sandbox_id = _failed_lab()
    sent = []
    monkeypatch.setattr(sandbox_service, "dispatch", sent.append)
    monkeypatch.setattr(provision, "dispatch", sent.append)

    class Runtime:
        def teardown(self, _):
            raise RuntimeError("private runtime diagnostics")

    monkeypatch.setattr(provision, "build_engine", Runtime)
    assert maintenance.expire_sandboxes.run() == 1
    job = sent[0]
    assert maintenance.expire_sandboxes.run() == 0
    for i in range(1, provision.MAX_ATTEMPTS + 1):
        provision.execute_lab_job.run(job)
        with sync_session() as db:
            op = db.get(LabOperation, UUID(job))
            row = db.get(Sandbox, sandbox_id)
            assert op.attempts == i
            assert row.needs_cleanup
            if i < provision.MAX_ATTEMPTS:
                assert op.retry_at > op.updated_at
                assert row.status == SandboxStatus.DESTROYING
        if i < provision.MAX_ATTEMPTS:
            provision.execute_lab_job.run(job)
            assert provision.recover_lab_jobs.run() == 0
            with sync_session() as db:
                op = db.get(LabOperation, UUID(job))
                assert op.attempts == i
                op.retry_at = utcnow() - timedelta(seconds=1)
            assert provision.recover_lab_jobs.run() == 1

    assert maintenance.expire_sandboxes.run() == 0
    with sync_session() as db:
        op = db.get(LabOperation, UUID(job))
        row = db.get(Sandbox, sandbox_id)
        assert op.status == "failed" and "private runtime" not in op.error_message
        assert row.status == SandboxStatus.ERROR and row.cleanup_blocked


async def test_cleanup_releases_quota_after_successful_teardown(monkeypatch):
    sandbox_id = _failed_lab()
    sent, removed = [], []
    monkeypatch.setattr(sandbox_service, "dispatch", sent.append)

    class Runtime:
        def teardown(self, sid):
            removed.append(sid)

    monkeypatch.setattr(provision, "build_engine", Runtime)
    assert maintenance.expire_sandboxes.run() == 1
    provision.execute_lab_job.run(sent[0])
    assert removed == [str(sandbox_id)]
    with sync_session() as db:
        row = db.get(Sandbox, sandbox_id)
        assert row.status == SandboxStatus.DESTROYED
        assert not row.needs_cleanup and not row.cleanup_blocked
