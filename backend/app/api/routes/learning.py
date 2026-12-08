import uuid
from typing import Literal

from fastapi import APIRouter, Query, Response

from app.api.deps import CurrentUser, DbSession
from app.schemas.learning import ChallengeCatalog, LearningLabEntry, LearningProgress, LearningTopic
from app.services import learning_service

router = APIRouter(tags=["learning"])


@router.get("/learning/progress", response_model=LearningProgress)
async def progress(db: DbSession, user: CurrentUser):
    return await learning_service.personal_progress(db, user)


@router.get("/learning/labs/{scenario_id}", response_model=LearningLabEntry)
async def lab_entry(scenario_id: uuid.UUID, db: DbSession, user: CurrentUser, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await learning_service.lab_entry(db, user, scenario_id)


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
