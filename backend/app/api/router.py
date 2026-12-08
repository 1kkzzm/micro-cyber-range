from fastapi import APIRouter

from .routes import (
    admin,
    assignments,
    attacks,
    auth,
    health,
    learning,
    sandboxes,
    scenarios,
    scoring,
    users,
)

api_router = APIRouter()
for r in (
    health,
    auth,
    users,
    scenarios,
    assignments,
    sandboxes,
    attacks,
    scoring,
    learning,
    admin,
):
    api_router.include_router(r.router)
