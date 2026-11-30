"""Strong scenario validators and RFC 9110 If-Match checks."""

import hashlib
import re

from fastapi import HTTPException
from pydantic import BaseModel

_ENTITY_TAG = r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"'
_LIST = re.compile(rf"[ \t]*(?:{_ENTITY_TAG})?(?:[ \t]*,[ \t]*(?:{_ENTITY_TAG})?)*[ \t]*")
_TAG = re.compile(_ENTITY_TAG)
# no-transform: CDNs such as Cloudflare compress responses and weaken the ETag to W/"..."
# on the way, which then never matches the strong tag If-Match is compared against.
NO_CACHE = "private, no-store, no-transform"


def entity_tag(model: BaseModel) -> str:
    digest = hashlib.sha256(model.model_dump_json().encode()).hexdigest()
    return f'"{digest}"'


def require_if_match(values: list[str] | None, current: str) -> None:
    """Require a revision-specific tag. A wildcard only tests existence."""
    value = ",".join(values or ()).strip(" \t")
    if not values or value == "*":
        raise HTTPException(
            428,
            "Cần If-Match với ETag phiên bản lấy từ GET scenario",
            headers={"Cache-Control": NO_CACHE},
        )
    if len(value) > 8192 or not _LIST.fullmatch(value) or not (tags := _TAG.findall(value)):
        raise HTTPException(400, "If-Match không hợp lệ")
    if current not in tags:
        raise HTTPException(412, "Scenario đã thay đổi; tải lại trước khi tiếp tục")
