from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    Body,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession, StaffUser
from app.api.preconditions import NO_CACHE, entity_tag, require_if_match
from app.models import UserRole
from app.schemas.common import Page
from app.schemas.sandbox import TopologyGraph
from app.schemas.scenario import (
    LabCategory,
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
IfMatch = Annotated[
    list[str] | None,
    Header(alias="If-Match", description="ETag theo phiên bản từ GET scenario; cần cho sửa và xóa"),
]
ETAG = {"ETag": {"description": "Strong scenario entity tag", "schema": {"type": "string"}}}
CREATED = {**ETAG, "Location": {"schema": {"type": "string"}}}
PRECONDITIONS = {
    400: {"description": "If-Match không hợp lệ"},
    412: {"description": "ETag không khớp phiên bản hiện tại"},
    428: {"description": "Cần If-Match với ETag của phiên bản"},
}


def _scenario_response(response: Response, model: ScenarioOut | ScenarioPublic, *, etag=True):
    response.headers["Cache-Control"] = NO_CACHE
    if etag:
        response.headers["ETag"] = entity_tag(model)
    return model


def _created(response: Response, request: Request, scenario):
    response.headers["Location"] = request.url_for("get_scenario", scenario_id=scenario.id).path
    return _scenario_response(response, ScenarioOut.model_validate(scenario))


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
    category: LabCategory | None = None,
    archived: bool = False,
):
    return await scenario_service.list_scenarios(
        db, user, limit, offset, category=category, archived=archived
    )


@router.post("", response_model=ScenarioOut, status_code=201, responses={201: {"headers": CREATED}})
async def create_scenario(
    body: ScenarioCreate, db: DbSession, user: StaffUser, request: Request, response: Response
):
    scenario = await scenario_service.create_scenario(db, author_id=user.id, **body.model_dump())
    return _created(response, request, scenario)


@router.post(
    "/import", response_model=ScenarioOut, status_code=201, responses={201: {"headers": CREATED}}
)
async def import_scenario(
    db: DbSession,
    user: StaffUser,
    request: Request,
    response: Response,
    file: UploadFile = File(...),
):
    data = await file.read(scenario_bundle.MAX_UPLOAD + 1)
    if len(data) > scenario_bundle.MAX_UPLOAD:
        raise HTTPException(413, "Bundle vượt giới hạn tải lên")
    filename = (file.filename or "").lower()
    if filename.endswith(".zip"):
        scenario = await scenario_service.import_zip(db, data, user.id)
    elif filename.endswith((".yaml", ".yml", ".json")):
        text = (
            await run_in_threadpool(scenario_bundle.decode_json_as_yaml, data)
            if filename.endswith(".json")
            else scenario_bundle.decode_yaml(data)
        )
        scenario = await scenario_service.create_scenario(
            db,
            topology_yaml=text,
            author_id=user.id,
            is_published=False,
        )
    else:
        raise HTTPException(415, "Chỉ nhận YAML, JSON hoặc ZIP")
    return _created(response, request, scenario)


@router.get(
    "/{scenario_id}",
    response_model=ScenarioOut | ScenarioPublic,
    responses={200: {"headers": ETAG}},
)
async def get_scenario(
    scenario_id: uuid.UUID, db: DbSession, user: CurrentUser, response: Response
):
    scenario = await scenario_service.load_scenario(db, scenario_id, user)
    model = ScenarioPublic if user.role == UserRole.STUDENT else ScenarioOut
    return _scenario_response(response, model.model_validate(scenario))


@router.get("/{scenario_id}/graph", response_model=TopologyGraph)
async def scenario_graph(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser):
    scenario = await scenario_service.load_scenario(db, scenario_id, user)
    return graph_service.topology_to_graph(
        parse_topology(scenario.authoring_yaml),
        hide_restricted=user.role == UserRole.STUDENT,
    )


@router.patch(
    "/{scenario_id}",
    response_model=ScenarioOut,
    responses={**PRECONDITIONS, 200: {"headers": ETAG}},
)
@router.put("/{scenario_id}", response_model=ScenarioOut, deprecated=True, responses=PRECONDITIONS)
async def update_scenario(
    scenario_id: uuid.UUID,
    body: ScenarioUpdate,
    db: DbSession,
    user: StaffUser,
    request: Request,
    response: Response,
    if_match: IfMatch = None,
):
    scenario = await scenario_service.load_scenario(db, scenario_id, user, lock=True)
    require_if_match(if_match, entity_tag(ScenarioOut.model_validate(scenario)))
    if body.is_archived is not None:
        if any(
            value is not None
            for value in (
                body.topology_yaml,
                body.is_published,
                body.learning_topic,
                body.learning_order,
            )
        ):
            raise HTTPException(
                422, "Archive or restore the scenario separately from other changes."
            )
        scenario = await scenario_service.set_archived(db, scenario, body.is_archived, user)
    else:
        scenario = await scenario_service.update_scenario(
            db,
            scenario,
            topology_yaml=body.topology_yaml,
            is_published=body.is_published,
            learning_topic=body.learning_topic,
            learning_order=body.learning_order,
        )
    # The legacy PUT transforms a partial payload; RFC 9110 disallows a validator on that response.
    return _scenario_response(
        response, ScenarioOut.model_validate(scenario), etag=request.method == "PATCH"
    )


@router.post(
    "/{scenario_id}/draft-copy",
    response_model=ScenarioOut,
    status_code=201,
    responses={201: {"headers": CREATED}, **PRECONDITIONS},
)
async def copy_scenario_draft(
    scenario_id: uuid.UUID,
    body: ScenarioCreate,
    db: DbSession,
    user: StaffUser,
    request: Request,
    response: Response,
    if_match: IfMatch = None,
):
    source = await scenario_service.load_scenario(db, scenario_id, user, lock=True)
    require_if_match(if_match, entity_tag(ScenarioOut.model_validate(source)))
    draft = await scenario_service.fork_scenario(
        db,
        source,
        topology_yaml=body.topology_yaml,
        author_id=user.id,
        learning_topic=body.learning_topic,
        learning_order=body.learning_order,
    )
    return _created(response, request, draft)


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT, responses=PRECONDITIONS)
async def delete_scenario(
    scenario_id: uuid.UUID, db: DbSession, user: StaffUser, if_match: IfMatch = None
):
    scenario = await scenario_service.load_scenario(db, scenario_id, user, lock=True)
    require_if_match(if_match, entity_tag(ScenarioOut.model_validate(scenario)))
    if await scenario_service.was_used(db, scenario_id):
        raise HTTPException(409, "Scenario đã có sandbox hoặc thuộc training đã xuất bản")
    await db.delete(scenario)
    await db.commit()
    # Imported bundles are immutable; retain assets pending offline retention/GC.
    return Response(status_code=204)
