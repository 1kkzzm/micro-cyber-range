from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, File, HTTPException, Query, Response, UploadFile, status

from app.api.deps import CurrentUser, DbSession, StaffUser
from app.models import UserRole
from app.schemas.common import Page
from app.schemas.sandbox import TopologyGraph
from app.schemas.scenario import (
    ScenarioCreate,
    ScenarioOut,
    ScenarioPublic,
    ScenarioSummary,
    ScenarioUpdate,
    ValidationResult,
)
from app.services import graph_service, scenario_bundle, scenario_service
from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology import parse_topology

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


@router.post(
    "/validate",
    response_model=ValidationResult,
    summary="Validate topology YAML (dùng cho editor của instructor)",
)
async def validate_topology(
    _: StaffUser,
    topology_yaml: str = Body(..., media_type="text/plain"),
) -> ValidationResult:
    return scenario_service.validate_yaml(topology_yaml)


@router.post(
    "/preview",
    response_model=TopologyGraph,
    summary="Xem trước graph của topology YAML (chưa lưu)",
    responses={422: {"description": "Topology không hợp lệ"}},
)
async def preview_topology(
    _: StaffUser,
    topology_yaml: str = Body(..., media_type="text/plain"),
) -> TopologyGraph:
    try:
        topo = parse_topology(topology_yaml)
    except TopologyValidationError as exc:
        raise HTTPException(422, detail=exc.errors) from exc
    return graph_service.topology_to_graph(topo)


@router.get("", response_model=Page[ScenarioSummary])
async def list_scenarios(
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return await scenario_service.list_scenarios(db, user, limit, offset)


@router.post("", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
async def create_scenario(body: ScenarioCreate, db: DbSession, user: StaffUser):
    return await scenario_service.create_scenario(
        db, topology_yaml=body.topology_yaml, author_id=user.id, is_published=body.is_published
    )


@router.post("/import", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
async def import_scenario(db: DbSession, user: StaffUser, file: UploadFile = File(...)):
    data = await file.read(scenario_bundle.MAX_UPLOAD + 1)
    if len(data) > scenario_bundle.MAX_UPLOAD:
        raise HTTPException(413, "Bundle vượt giới hạn tải lên")
    filename = (file.filename or "").lower()
    if filename.endswith(".zip"):
        return await scenario_service.import_zip(db, data, user.id)
    if filename.endswith((".yaml", ".yml")):
        return await scenario_service.create_scenario(
            db,
            topology_yaml=scenario_bundle.decode_yaml(data),
            author_id=user.id,
            is_published=False,
        )
    raise HTTPException(415, "Chỉ nhận YAML hoặc ZIP")


@router.get("/{scenario_id}", response_model=ScenarioOut | ScenarioPublic)
async def get_scenario(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser):
    scenario = await scenario_service.load_scenario(db, scenario_id, user)
    if user.role == UserRole.STUDENT:
        return ScenarioPublic.model_validate(scenario)
    return ScenarioOut.model_validate(scenario)


@router.get("/{scenario_id}/graph", response_model=TopologyGraph)
async def scenario_graph(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser):
    scenario = await scenario_service.load_scenario(db, scenario_id, user)
    return graph_service.topology_to_graph(
        parse_topology(scenario.topology_yaml),
        hide_restricted=user.role == UserRole.STUDENT,
    )


@router.put("/{scenario_id}", response_model=ScenarioOut)
async def update_scenario(
    scenario_id: uuid.UUID,
    body: ScenarioUpdate,
    db: DbSession,
    user: StaffUser,
):
    scenario = await scenario_service.load_scenario(db, scenario_id, user, lock=True)
    return await scenario_service.update_scenario(
        db,
        scenario,
        topology_yaml=body.topology_yaml,
        is_published=body.is_published,
        version=body.version,
    )


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scenario(scenario_id: uuid.UUID, db: DbSession, user: StaffUser):
    scenario = await scenario_service.load_scenario(db, scenario_id, user, lock=True)
    if await scenario_service.was_used(db, scenario_id):
        raise HTTPException(409, "Scenario có lịch sử sandbox")
    await db.delete(scenario)
    await db.commit()
    # Imported bundles are immutable; retain assets pending offline retention/GC.
    return Response(status_code=204)
