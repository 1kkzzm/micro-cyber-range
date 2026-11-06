"""Task vòng đời sandbox — cầu nối giữa DB (backend) và Orchestrator (library)."""

from __future__ import annotations

from app.services import event_bus
from app.workers.celery_app import celery_app


def _emit(sandbox_id: str):
    """Callback truyền vào Orchestrator.provision(on_event=...)."""

    def _cb(event: dict) -> None:
        event_bus.publish_sync(event_bus.sandbox_channel(sandbox_id), event)

    return _cb


@celery_app.task(bind=True, max_retries=0, soft_time_limit=120)
def provision_sandbox(self, sandbox_id: str) -> dict:
    # TODO(INFRA+BE) [Step 3/4]:
    #   with sync_session() as db:
    #     sb = db.get(Sandbox, UUID(sandbox_id)); transition -> PROVISIONING; commit
    #     topo = parse_topology(sb.scenario.topology_yaml)
    #     base_dir = settings.topologies_dir / (sb.scenario.assets_dir or sb.scenario.slug)
    #     flags = {c.key: generate_flag(sandbox_id, c.key) for c in topo.challenges if c.type=="flag"}
    #   state = Orchestrator(network=get_driver(settings.network_driver)).provision(
    #             sandbox_id, topo, base_dir=base_dir, flags=flags, on_event=_emit(sandbox_id))
    #   with sync_session() as db:
    #     sb.runtime_state = state.to_dict(); sb.provision_seconds = state.provision_seconds
    #     cập nhật SandboxNode.status/container_name; status=RUNNING; started_at=now
    #   Tự động start traffic có autostart=True (attacks.start_traffic.delay(...))
    #   except: status=ERROR, error_message=str(exc); publish provision.failed
    raise NotImplementedError


@celery_app.task(bind=True, max_retries=2, default_retry_delay=5)
def teardown_sandbox(self, sandbox_id: str, final_status: str = "destroyed") -> None:
    # TODO(INFRA+BE): Orchestrator().teardown(sandbox_id, state_from_db)
    #   -> status=final_status, destroyed_at=now; publish {"type": "sandbox.destroyed"}
    raise NotImplementedError


@celery_app.task(bind=True)
def reset_sandbox(self, sandbox_id: str) -> None:
    # TODO(INFRA+BE): teardown rồi provision lại (flag giữ nguyên vì HMAC theo sandbox_id)
    raise NotImplementedError


@celery_app.task
def node_action(sandbox_id: str, node: str, action: str) -> None:
    # TODO(INFRA) [Step 5]: Orchestrator().node_action(...) + publish node.status
    raise NotImplementedError
