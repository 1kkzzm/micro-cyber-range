import uuid
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbSession, PracticeUser
from app.schemas.learning import (
    ChallengeCatalog,
    LearningLabEntry,
    LearningProgress,
    LearningTopic,
    TcpInstance,
)
from app.schemas.scoring import SubmitResult
from app.services import flag_service, learning_service, scoring_service, tcp_challenge
from orchestrator.topology.schema import FlagArtifact, FlagInjection

router = APIRouter(tags=["learning"])


class StandaloneFlag(BaseModel):
    flag: str = Field(min_length=1, max_length=128)


@router.get("/learning/progress", response_model=LearningProgress)
async def progress(db: DbSession, user: CurrentUser):
    return await learning_service.personal_progress(db, user)


@router.get("/learning/labs/{scenario_id}", response_model=LearningLabEntry)
async def lab_entry(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await learning_service.lab_entry(db, user, scenario_id)


@router.get(
    "/learning/labs/{scenario_id}/challenges/{key}/file",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
async def challenge_file(scenario_id: uuid.UUID, key: str, db: DbSession, user: CurrentUser):
    challenge, delivery = await learning_service.load_standalone(db, user, scenario_id, key, "file")
    spec = challenge.spec["flag"]
    payload = (
        FlagArtifact.model_validate(spec["file"])
        if spec.get("file")
        else FlagInjection.model_validate(spec["inject"])
    )
    filename = quote(delivery.filename or "challenge", safe="")
    return Response(
        payload.render(flag_service.standalone_flag(user.id, challenge.id)),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/learning/labs/{scenario_id}/challenges/{key}/instance",
    response_model=TcpInstance,
    status_code=status.HTTP_201_CREATED,
)
async def challenge_instance(
    scenario_id: uuid.UUID, key: str, db: DbSession, user: PracticeUser, response: Response
):
    challenge, _ = await learning_service.load_standalone(db, user, scenario_id, key, "tcp")
    response.headers["Cache-Control"] = "no-store"
    return await tcp_challenge.open_instance(user.id, challenge.id)


@router.post(
    "/learning/labs/{scenario_id}/challenges/{key}/submissions", response_model=SubmitResult
)
async def challenge_submission(
    scenario_id: uuid.UUID, key: str, body: StandaloneFlag, db: DbSession, user: PracticeUser
):
    challenge, _ = await learning_service.load_standalone(db, user, scenario_id, key)
    return await scoring_service.submit_standalone_flag(db, challenge, user, body.flag)


@router.get("/challenges", response_model=ChallengeCatalog)
async def catalog(
    db: DbSession,
    user: CurrentUser,
    q: str = Query("", max_length=100),
    category: str = Query("", max_length=80),
    difficulty: Literal["easy", "medium", "hard"] | None = None,
    solved: bool | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return await learning_service.challenge_catalog(
        db,
        user,
        q=q.strip(),
        category=category,
        difficulty=difficulty,
        solved=solved,
        limit=limit,
        offset=offset,
    )


@router.get("/learning/path", response_model=list[LearningTopic])
async def path(db: DbSession, user: CurrentUser):
    return await learning_service.learning_path(db, user)
