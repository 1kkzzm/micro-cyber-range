import logging
import re

import structlog

from .config import settings


class _WebSocketQueryFilter(logging.Filter):
    """Bỏ query của URL WS, giữ nguyên args mà Uvicorn AccessFormatter cần."""

    _query = re.compile(r"""(/ws/[^?\s"']*)\?[^\s"']*""")

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._query.sub(r"\1?[redacted]", str(record.msg))
        if isinstance(record.args, tuple):
            record.args = tuple(
                self._query.sub(r"\1?[redacted]", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


_ws_query_filter = _WebSocketQueryFilter()


def setup_logging() -> None:
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    for name in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(name).addFilter(_ws_query_filter)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer()
            if settings.env == "dev"
            else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level)
        ),
    )
