from fastapi import APIRouter

from .routes import (
    admin,
    assignments,
    attacks,
    auth,
    health,
    sandboxes,
    scenarios,
    scoring,
    users,
)

api_router = APIRouter()
for r in (health, auth, users, scenarios, assignments, sandboxes, attacks, scoring, admin):
    api_router.include_router(r.router)
