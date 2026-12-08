import uuid

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession, StaffUser
from app.schemas.common import Page
from app.schemas.training import TrainingDraft, TrainingOut, TrainingSummary
from app.services import training_service

router = APIRouter(prefix="/trainings", tags=["trainings"])


@router.get("", response_model=Page[TrainingSummary])
async def list_trainings(
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(24, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return await training_service.list_trainings(db, user, limit, offset)


@router.get("/{training_id}", response_model=TrainingOut)
async def get_training(training_id: uuid.UUID, db: DbSession, user: CurrentUser):
    training = await training_service.get_training(db, training_id, user)
    return await training_service.detail(db, training, user)


@router.post("", response_model=TrainingOut, status_code=201)
async def create_training(body: TrainingDraft, db: DbSession, user: StaffUser):
    training = await training_service.save_draft(db, body, user)
    return await training_service.detail(db, training, user)


@router.put("/{training_id}", response_model=TrainingOut)
async def update_training(
    training_id: uuid.UUID, body: TrainingDraft, db: DbSession, user: StaffUser
):
    training = await training_service.get_training(db, training_id, user, lock=True)
    await training_service.save_draft(db, body, user, training)
    return await training_service.detail(db, training, user)


@router.post("/{training_id}/publish", response_model=TrainingOut)
async def publish_training(training_id: uuid.UUID, db: DbSession, user: StaffUser):
    training = await training_service.get_training(db, training_id, user, lock=True)
    await training_service.publish(db, training, user)
    return await training_service.detail(db, training, user)
