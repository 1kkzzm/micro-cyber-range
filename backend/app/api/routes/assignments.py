from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession, StaffUser, todo
from app.schemas.scenario import AssignmentCreate, AssignmentOut

router = APIRouter(prefix="/assignments", tags=["assignments"])


@router.post("", response_model=list[AssignmentOut], status_code=status.HTTP_201_CREATED)
async def assign(body: AssignmentCreate, db: DbSession, user: StaffUser):
    todo("Step 4", "LAB", "giao scenario cho danh sách student (bỏ qua bản ghi đã tồn tại)")


@router.get("", response_model=list[AssignmentOut])
async def list_assignments(db: DbSession, user: CurrentUser, scenario_id: uuid.UUID | None = None):
    # Student: bài của mình. Staff: lọc theo scenario_id.
    todo("Step 4", "LAB", "danh sách assignment")


@router.delete("/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unassign(assignment_id: uuid.UUID, db: DbSession, user: StaffUser):
    todo("Step 4", "LAB", "hủy giao bài")
