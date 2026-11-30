import json
import os
import sys
from pathlib import Path

from app.workers import vpn_runtime
from app.workers.celery_app import celery_app

activate = vpn_runtime.activate
marker = Path(__file__).with_name("interrupted.json")


def activate_then_interrupt(runtime, state, spec):
    activate(runtime, state, spec)
    if not marker.exists():
        vpn = state.vpn
        marker.write_text(
            json.dumps(
                {
                    "sandbox": state.sandbox_id,
                    "port": vpn.port,
                    "container": vpn.container_id,
                }
            )
        )
        os._exit(71)


vpn_runtime.activate = activate_then_interrupt
celery_app.start(sys.argv[1:])
