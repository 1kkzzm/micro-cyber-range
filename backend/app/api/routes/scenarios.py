from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, File, HTTPException, Query, UploadFile, status

from app.api.deps import CurrentUser, DbSession, StaffUser, todo
from app.schemas.common import Page
from app.schemas.sandbox import TopologyGraph
from app.schemas.scenario import (
    ScenarioCreate,
    ScenarioOut,
    ScenarioSummary,
    ScenarioUpdate,
    ValidationResult,
)
from app.services import graph_service, scenario_service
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
    # TODO(LAB) [Step 4]: student chỉ thấy scenario đã published VÀ được assign
    todo("Step 4", "LAB", "list scenarios theo quyền")


@router.post("", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
async def create_scenario(body: ScenarioCreate, db: DbSession, user: StaffUser):
    # gọi scenario_service.create_scenario(...)
    todo("Step 4", "LAB", "tạo scenario từ YAML")


@router.post("/import", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
async def import_scenario(db: DbSession, user: StaffUser, file: UploadFile = File(...)):
    # TODO(LAB): nhận .yaml hoặc .zip (topology.yaml + configs/). Zip: giải nén an toàn
    #   (chặn zip-slip, giới hạn 5MB) vào CR_TOPOLOGIES_DIR/<slug>/ rồi set assets_dir.
    todo("Step 4", "LAB", "import scenario (.yaml/.zip)")


@router.get("/{scenario_id}", response_model=ScenarioOut)
async def get_scenario(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser):
    todo("Step 4", "LAB", "chi tiết scenario (student không thấy topology_yaml đầy đủ?)")


@router.get("/{scenario_id}/graph", response_model=TopologyGraph)
async def scenario_graph(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser):
    todo("Step 5", "LAB", "graph tĩnh của scenario")


@router.put("/{scenario_id}", response_model=ScenarioOut)
async def update_scenario(
    scenario_id: uuid.UUID, body: ScenarioUpdate, db: DbSession, user: StaffUser
):
    todo("Step 4", "LAB", "cập nhật scenario + version")


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scenario(scenario_id: uuid.UUID, db: DbSession, user: StaffUser):
    todo("Step 4", "LAB", "xóa scenario (409 nếu còn sandbox active)")
