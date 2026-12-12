from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.models import LabOperation, SandboxStatus, Scenario, User, UserRole
from app.schemas.common import Page
from app.schemas.sandbox import (
    NodeAction,
    SandboxAccepted,
    SandboxAction,
    SandboxCreate,
    SandboxOperationAccepted,
    SandboxOperationOut,
    SandboxOut,
    TopologyGraph,
)
from app.services import audit, graph_service, lab_operations, sandbox_service, vpn_keys
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import DESKTOP_PORTS, NodeKind

router = APIRouter(prefix="/sandboxes", tags=["sandboxes"])
ACCEPTED = {
    202: {
        "headers": {
            "Location": {
                "description": "URL tra cứu trạng thái job",
                "schema": {"type": "string"},
            }
        }
    }
}


def _accepted_url(request: Request, response: Response, sandbox_id, job_id) -> str:
    url = request.url_for("get_sandbox_operation", sandbox_id=sandbox_id, job_id=job_id).path
    response.headers["Location"] = url
    response.headers["Cache-Control"] = "private, no-store"
    return url


def _accepted_action(request: Request, response: Response, op: LabOperation):
    return SandboxOperationAccepted(
        job_id=op.id,
        status=op.status,
        status_url=_accepted_url(request, response, op.sandbox_id, op.id),
    )


@router.post(
    "",
    response_model=SandboxAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=ACCEPTED,
    summary="Tạo sandbox (provision bất đồng bộ qua Celery)",
)
async def create_sandbox(
    body: SandboxCreate,
    db: DbSession,
    user: CurrentUser,
    request: Request,
    response: Response,
):
    if body.owner_id not in (None, user.id) and user.role == UserRole.STUDENT:
        raise HTTPException(403, "Chỉ có thể tạo sandbox của mình")
    owner = user if body.owner_id in (None, user.id) else await db.get(User, body.owner_id)
    if (
        owner is None
        or not owner.is_active
        or (owner.id != user.id and owner.role != UserRole.STUDENT)
    ):
        raise HTTPException(422, "Tài khoản nhận sandbox không hợp lệ")
    sandbox = await sandbox_service.create_sandbox(
        db, scenario_id=body.scenario_id, owner=owner, requested_by=user
    )
    job_id = uuid.UUID(sandbox.celery_task_id)
    return SandboxAccepted(
        **SandboxOut.model_validate(sandbox).model_dump(),
        job_id=job_id,
        status_url=_accepted_url(request, response, sandbox.id, job_id),
    )


@router.get("", response_model=Page[SandboxOut])
async def list_sandboxes(
    db: DbSession,
    user: CurrentUser,
    status_: SandboxStatus | None = Query(None, alias="status"),
    owner_id: uuid.UUID | None = None,
    scenario_id: uuid.UUID | None = None,
    cleanup_blocked: bool | None = None,
    include_destroyed: bool = True,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return await sandbox_service.list_sandboxes(
        db,
        user,
        status_=status_,
        owner_id=owner_id,
        scenario_id=scenario_id,
        cleanup_blocked=cleanup_blocked,
        include_destroyed=include_destroyed,
        limit=limit,
        offset=offset,
    )


@router.get("/{sandbox_id}", response_model=SandboxOut)
async def get_sandbox(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await sandbox_service.get_sandbox_for_user(db, sandbox_id, user, load_nodes=True)


def _vpn_operation_pending(pending: LabOperation | None, node: str) -> bool:
    return pending is not None and pending.node in (None, node)


@router.get(
    "/{sandbox_id}/vpn-config",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
    summary="Tải cấu hình WireGuard của sandbox đang chạy (chỉ owner)",
)
async def download_vpn_config(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    sandbox = await sandbox_service.get_sandbox_for_user(
        db, sandbox_id, user, lock=True, load_nodes=True
    )
    if sandbox.owner_id != user.id:
        raise HTTPException(403, "Chỉ owner được tải cấu hình WireGuard")
    vpn = vpn_keys.ready_state(sandbox)
    if vpn is None or _vpn_operation_pending(
        await db.scalar(lab_operations.pending_for(sandbox_id)), vpn.node
    ):
        raise HTTPException(409, "Cấu hình WireGuard chưa sẵn sàng")
    try:
        profile = vpn_keys.client_config(str(sandbox_id), vpn)
    except ValueError:
        raise HTTPException(409, "Cấu hình WireGuard đã thay đổi, hãy khởi động lại lab") from None
    audit.record(
        db,
        action="vpn.config.download",
        user_id=user.id,
        target_type="sandbox",
        target_id=str(sandbox_id),
        detail={"node": vpn.node},
    )
    await db.commit()
    return Response(
        profile,
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="lab-{sandbox_id.hex[:8]}.conf"',
        },
    )


@router.get(
    "/{sandbox_id}/topology",
    response_model=TopologyGraph,
    summary="Graph + trạng thái node hiện tại (Cytoscape)",
)
async def sandbox_topology(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    sandbox = await sandbox_service.get_sandbox_for_user(db, sandbox_id, user, load_nodes=True)
    scenario = await db.get(Scenario, sandbox.scenario_id)
    graph = graph_service.topology_to_graph(
        parse_topology(scenario.topology_yaml),
        {node.name: node.status for node in sandbox.nodes},
        hide_restricted=user.role == UserRole.STUDENT,
    )
    if sandbox.owner_id == user.id:
        vpn_node = next((node for node in sandbox.nodes if node.kind == NodeKind.VPN), None)
        if vpn_node is not None:
            pending = await db.scalar(lab_operations.pending_for(sandbox_id))
            if _vpn_operation_pending(pending, vpn_node.name):
                graph.vpn_config_status = "pending"
            elif vpn_keys.ready_state(sandbox) is not None:
                graph.vpn_config_status = "ready"
            else:
                graph.vpn_config_status = "unavailable"
    if not settings.desktop_enabled:
        for node in graph.nodes:
            if node.console in DESKTOP_PORTS:
                node.accessible = False
    graph.sandbox_id = sandbox.id
    graph.scenario_title = scenario.title
    graph.sandbox_status = sandbox.status
    graph.lifecycle_revision = sandbox.lifecycle_revision
    graph.runtime_generation = sandbox.runtime_generation
    graph.provision_seconds = sandbox.provision_seconds
    graph.expires_at = sandbox.expires_at
    graph.layout_key = f"{scenario.id}:{sandbox.scenario_version}"
    return graph


@router.get("/{sandbox_id}/operations/{job_id}", response_model=SandboxOperationOut)
async def get_sandbox_operation(
    sandbox_id: uuid.UUID,
    job_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    response: Response,
):
    await sandbox_service.get_sandbox_for_user(db, sandbox_id, user)
    operation = await db.scalar(
        select(LabOperation).where(
            LabOperation.id == job_id,
            LabOperation.sandbox_id == sandbox_id,
        )
    )
    if operation is None:
        raise HTTPException(404, "Không tìm thấy job của sandbox")
    response.headers["Cache-Control"] = "private, no-store"
    return operation


@router.post(
    "/{sandbox_id}/actions/{action}",
    response_model=SandboxOperationAccepted,
    status_code=202,
    responses=ACCEPTED,
)
async def sandbox_action(
    sandbox_id: uuid.UUID,
    action: SandboxAction,
    db: DbSession,
    user: CurrentUser,
    request: Request,
    response: Response,
):
    op = await sandbox_service.enqueue_action(db, sandbox_id, user, action)
    return _accepted_action(request, response, op)


@router.delete(
    "/{sandbox_id}", response_model=SandboxOperationAccepted, status_code=202, responses=ACCEPTED
)
async def destroy_sandbox(
    sandbox_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    request: Request,
    response: Response,
):
    op = await sandbox_service.enqueue_action(db, sandbox_id, user, "destroy")
    return _accepted_action(request, response, op)


@router.post(
    "/{sandbox_id}/nodes/{node}/actions/{action}",
    response_model=SandboxOperationAccepted,
    status_code=202,
    responses=ACCEPTED,
)
async def node_action(
    sandbox_id: uuid.UUID,
    node: str,
    action: NodeAction,
    db: DbSession,
    user: CurrentUser,
    request: Request,
    response: Response,
):
    op = await sandbox_service.enqueue_action(db, sandbox_id, user, action, node=node)
    return _accepted_action(request, response, op)
