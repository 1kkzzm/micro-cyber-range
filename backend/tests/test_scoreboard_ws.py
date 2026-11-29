"""Exercise the scoring event through Redis Pub/Sub and the ASGI WebSocket route."""

import asyncio
import json
import uuid

from app.main import app
from app.services import event_bus, ws_ticket
from tests.test_ws_auth import _user


async def test_scoreboard_forwards_published_update():
    uid = (await _user("score-user")).id
    ticket = await ws_ticket.issue(uid)

    async with event_bus.get_async_redis() as redis:
        incoming = asyncio.Queue()
        outgoing = asyncio.Queue()
        scope = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "scheme": "ws",
            "path": "/ws/scoreboard",
            "raw_path": b"/ws/scoreboard",
            "headers": [],
            "query_string": f"ticket={ticket}".encode(),
            "subprotocols": [],
            "root_path": "",
            "client": ("test", 1),
            "server": ("test", 80),
        }
        await incoming.put({"type": "websocket.connect"})
        connection = asyncio.create_task(app(scope, incoming.get, outgoing.put))
        try:
            async with asyncio.timeout(3):
                assert (await outgoing.get())["type"] == "websocket.accept"
                while not (await redis.pubsub_numsub(event_bus.SCOREBOARD_CHANNEL))[0][1]:  # noqa: ASYNC110 - query broker subscription state
                    await asyncio.sleep(0.01)
                await event_bus.publish(
                    event_bus.SCOREBOARD_CHANNEL,
                    {
                        "type": "score.updated",
                        "scenario_id": str(uuid.uuid4()),
                        "user_id": str(uid),
                        "score": 200,
                    },
                )
                frame = await outgoing.get()
                assert frame["type"] == "websocket.send"
                event = json.loads(frame["text"])
                assert (event["type"], event["user_id"], event["score"]) == (
                    "score.updated",
                    str(uid),
                    200,
                )
        finally:
            await incoming.put({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(connection, 3)
