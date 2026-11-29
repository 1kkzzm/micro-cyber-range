from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, DbSession
from app.models import SandboxStatus, Scenario, User, UserRole
from app.schemas.common import JobAccepted, Page
from app.schemas.sandbox import (
    NodeAction,
    SandboxAction,
    SandboxCreate,
    SandboxOut,
    TopologyGraph,
)
from app.services import graph_service, sandbox_service
from orchestrator.topology import parse_topology

router = APIRouter(prefix="/sandboxes", tags=["sandboxes"])


@router.post(
    "",
    response_model=SandboxOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Tạo sandbox (provision bất đồng bộ qua Celery)",
)
async def create_sandbox(body: SandboxCreate, db: DbSession, user: CurrentUser):
    if body.owner_id not in (None, user.id) and user.role == UserRole.STUDENT:
        raise HTTPException(403, "Chỉ có thể tạo sandbox của mình")
    owner = user if body.owner_id in (None, user.id) else await db.get(User, body.owner_id)
    if (
        owner is None
        or not owner.is_active
        or (owner.id != user.id and owner.role != UserRole.STUDENT)
    ):
        raise HTTPException(422, "Tài khoản nhận sandbox không hợp lệ")
    return await sandbox_service.create_sandbox(
        db, scenario_id=body.scenario_id, owner=owner, requested_by=user
    )


@router.get("", response_model=Page[SandboxOut])
async def list_sandboxes(
    db: DbSession,
    user: CurrentUser,
    status_: SandboxStatus | None = Query(None, alias="status"),
    owner_id: uuid.UUID | None = None,
    scenario_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return await sandbox_service.list_sandboxes(
        db,
        user,
        status_=status_,
        owner_id=owner_id,
        scenario_id=scenario_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{sandbox_id}", response_model=SandboxOut)
async def get_sandbox(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await sandbox_service.get_sandbox_for_user(db, sandbox_id, user, load_nodes=True)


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
    graph.sandbox_id = sandbox.id
    graph.layout_key = f"{scenario.id}:{sandbox.scenario_version}"
    return graph


@router.post(
    "/{sandbox_id}/actions/{action}",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="start | stop | reset sandbox",
)
async def sandbox_action(
    sandbox_id: uuid.UUID, action: SandboxAction, db: DbSession, user: CurrentUser
):
    return JobAccepted(job_id=await sandbox_service.enqueue_action(db, sandbox_id, user, action))


@router.delete(
    "/{sandbox_id}",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Destroy sandbox",
)
async def destroy_sandbox(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return JobAccepted(job_id=await sandbox_service.enqueue_action(db, sandbox_id, user, "destroy"))


@router.post(
    "/{sandbox_id}/nodes/{node}/actions/{action}",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="start | stop | restart 1 node",
)
async def node_action(
    sandbox_id: uuid.UUID, node: str, action: NodeAction, db: DbSession, user: CurrentUser
):
    return JobAccepted(
        job_id=await sandbox_service.enqueue_action(db, sandbox_id, user, action, node=node)
    )
