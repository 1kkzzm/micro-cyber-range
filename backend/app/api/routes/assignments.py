from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, StaffUser
from app.models import Assignment, User, UserRole
from app.schemas.common import Page
from app.schemas.scenario import AssignmentCreate, AssignmentOut, AssignmentStudent
from app.services import scenario_service

router = APIRouter(prefix="/assignments", tags=["assignments"])


@router.post("", response_model=list[AssignmentOut], status_code=status.HTTP_201_CREATED)
async def assign(body: AssignmentCreate, db: DbSession, user: StaffUser):
    scenario = await scenario_service.load_scenario(db, body.scenario_id, user, lock=True)
    if scenario.is_archived:
        raise HTTPException(409, "Restore the scenario before assigning it.")
    student_ids = list(dict.fromkeys(body.student_ids))
    eligible = (
        await db.scalars(
            select(User.id).where(
                User.id.in_(student_ids), User.role == UserRole.STUDENT, User.is_active.is_(True)
            )
        )
    ).all()
    if set(eligible) != set(student_ids):
        raise HTTPException(422, "Danh sách chứa tài khoản không phải sinh viên đang hoạt động")
    existing = {
        item.student_id: item
        for item in (
            await db.scalars(
                select(Assignment).where(
                    Assignment.scenario_id == body.scenario_id,
                    Assignment.student_id.in_(student_ids),
                )
            )
        ).all()
    }
    rows = []
    for student_id in student_ids:
        row = existing.get(student_id)
        if row is None:
            row = Assignment(
                scenario_id=body.scenario_id,
                student_id=student_id,
                assigned_by=user.id,
                due_at=body.due_at,
            )
            db.add(row)
        rows.append(row)
    await db.commit()
    return rows


@router.get("", response_model=list[AssignmentOut])
async def list_assignments(db: DbSession, user: CurrentUser, scenario_id: uuid.UUID | None = None):
    stmt = select(Assignment)
    if user.role == UserRole.STUDENT:
        stmt = stmt.where(Assignment.student_id == user.id)
    if scenario_id is not None:
        stmt = stmt.where(Assignment.scenario_id == scenario_id)
    return (await db.scalars(stmt.order_by(Assignment.created_at.desc(), Assignment.id))).all()


@router.get("/students", response_model=Page[AssignmentStudent])
async def eligible_students(
    db: DbSession,
    _: StaffUser,
    q: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    stmt = select(User).where(User.role == UserRole.STUDENT, User.is_active.is_(True))
    if q.strip():
        stmt = stmt.where(User.username.icontains(q.strip(), autoescape=True))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    students = await db.scalars(stmt.order_by(User.username, User.id).limit(limit).offset(offset))
    return {"items": students.all(), "total": total, "limit": limit, "offset": offset}


@router.delete("/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unassign(assignment_id: uuid.UUID, db: DbSession, user: StaffUser):
    row = await db.get(Assignment, assignment_id)
    if row is None:
        raise HTTPException(404, "Không tìm thấy assignment")
    await scenario_service.load_scenario(db, row.scenario_id, user, lock=True)
    row = await db.get(Assignment, assignment_id, populate_existing=True)
    if row is None:
        raise HTTPException(404, "Không tìm thấy assignment")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)
