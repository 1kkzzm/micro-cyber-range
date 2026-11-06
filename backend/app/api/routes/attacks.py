from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, StaffUser, todo
from app.schemas.activity import AttackCatalogItem, AttackRunCreate, AttackRunOut, IdsAlertOut
from app.schemas.common import Page

router = APIRouter(prefix="/sandboxes/{sandbox_id}", tags=["attacks & traffic"])


@router.get(
    "/attacks",
    response_model=list[AttackCatalogItem],
    summary="Danh mục attack định nghĩa trong scenario",
)
async def attack_catalog(sandbox_id: uuid.UUID, db: DbSession, user: StaffUser):
    todo("Step 7", "SEC", "đọc topo.attacks")


@router.post(
    "/attacks/{attack_key}/run",
    response_model=AttackRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Kích hoạt attack (Red Team)",
)
async def run_attack(
    sandbox_id: uuid.UUID,
    attack_key: str,
    body: AttackRunCreate,
    db: DbSession,
    user: StaffUser,
):
    # Tạo AttackRun(QUEUED) -> run_attack.delay(run_id). Chỉ instructor/admin.
    todo("Step 7", "SEC", "enqueue attack")


@router.get("/attack-runs", response_model=list[AttackRunOut])
async def list_attack_runs(sandbox_id: uuid.UUID, db: DbSession, user: StaffUser):
    todo("Step 7", "SEC", "lịch sử attack")


@router.post(
    "/traffic/{profile}/{action}",
    response_model=AttackRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="start | stop benign traffic",
)
async def traffic_action(
    sandbox_id: uuid.UUID, profile: str, action: str, db: DbSession, user: StaffUser
):
    todo("Step 7", "SEC", "điều khiển traffic generator")


@router.get("/alerts", response_model=Page[IdsAlertOut], summary="Alert Suricata của sandbox")
async def list_alerts(
    sandbox_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    todo("Step 7", "SEC", "đọc ids_alerts")
