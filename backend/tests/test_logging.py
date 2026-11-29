import logging

import pytest
from uvicorn.logging import AccessFormatter

from app.core.logging import _WebSocketQueryFilter


@pytest.mark.parametrize(
    "query",
    ["ticket=secret", "ticket=secret&node=r1", "%74icket=secret", "x=1&ticket=secret"],
)
def test_websocket_query_is_removed_from_uvicorn_handshake_log(query):
    record = logging.LogRecord(
        "uvicorn.error",
        logging.INFO,
        "",
        0,
        '%s - "WebSocket %s" [accepted]',
        ("127.0.0.1:1234", f"/ws/sandboxes/lab/events?{query}"),
        None,
    )
    assert _WebSocketQueryFilter().filter(record)
    assert "secret" not in record.getMessage()
    assert "/ws/sandboxes/lab/events?[redacted]" in record.getMessage()


def test_redacted_access_log_preserves_uvicorn_formatter_arguments():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/ws/scoreboard?ticket=secret", "1.1", 403),
        None,
    )
    _WebSocketQueryFilter().filter(record)
    result = AccessFormatter("%(request_line)s %(status_code)s", use_colors=False).format(record)
    assert "secret" not in result
    assert "GET /ws/scoreboard?[redacted] HTTP/1.1" in result
    assert "403" in result
