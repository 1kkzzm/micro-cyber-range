from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Generic, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict

T = TypeVar("T")


def _with_timezone(value: datetime) -> datetime:
    # SQLite omits the UTC offset on read. Browsers interpret naive timestamps as local time.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


Timestamp = Annotated[datetime, AfterValidator(_with_timezone)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Message(BaseModel):
    detail: str


class JobAccepted(BaseModel):
    """Trả về 202 cho thao tác bất đồng bộ (Celery)."""

    job_id: str
    status: str = "queued"
