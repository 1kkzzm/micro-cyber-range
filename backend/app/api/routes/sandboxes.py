from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, todo
from app.models import SandboxStatus
from app.schemas.common import JobAccepted, Page
from app.schemas.sandbox import (
    NodeAction,
    SandboxAction,
    SandboxCreate,
    SandboxOut,
    TopologyGraph,
)

router = APIRouter(prefix="/sandboxes", tags=["sandboxes"])


@router.post(
    "",
    response_model=SandboxOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Tạo sandbox (provision bất đồng bộ qua Celery)",
)
async def create_sandbox(body: SandboxCreate, db: DbSession, user: CurrentUser):
    # -> sandbox_service.create_sandbox(...)
    todo("Step 4", "LAB", "tạo sandbox + enqueue provision")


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
    # Student: chỉ của mình. Instructor/Admin: tất cả, lọc được theo owner/scenario.
    todo("Step 4", "LAB", "list sandboxes")


@router.get("/{sandbox_id}", response_model=SandboxOut)
async def get_sandbox(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    todo("Step 4", "LAB", "chi tiết sandbox")


@router.get(
    "/{sandbox_id}/topology",
    response_model=TopologyGraph,
    summary="Graph + trạng thái node hiện tại (Cytoscape)",
)
async def sandbox_topology(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    # parse scenario.topology_yaml -> graph_service.topology_to_graph(topo, {node: status},
    #   hide_restricted = user là student)
    todo("Step 5", "LAB", "graph sandbox")


@router.post(
    "/{sandbox_id}/actions/{action}",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="start | stop | reset sandbox",
)
async def sandbox_action(
    sandbox_id: uuid.UUID, action: SandboxAction, db: DbSession, user: CurrentUser
):
    todo("Step 4", "LAB", "điều khiển sandbox qua state machine + Celery")


@router.delete(
    "/{sandbox_id}",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Destroy sandbox",
)
async def destroy_sandbox(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    todo("Step 4", "LAB", "destroy sandbox -> teardown_sandbox.delay")


@router.post(
    "/{sandbox_id}/nodes/{node}/actions/{action}",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="start | stop | restart 1 node",
)
async def node_action(
    sandbox_id: uuid.UUID, node: str, action: NodeAction, db: DbSession, user: CurrentUser
):
    todo("Step 5", "LAB", "điều khiển node -> node_action.delay")
