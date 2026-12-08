"""Run with docker compose exec -T worker python - < scripts/check_platform_metrics.py."""

import os
from contextlib import closing

import docker

host = os.environ.get("CR_PLATFORM_DOCKER_HOST")
assert host == "unix:///run/platform-metrics/docker.sock", "Use the platform metrics proxy"
project = os.environ.get("CR_COMPOSE_PROJECT", "cyberrange")

with closing(docker.DockerClient(base_url=host, timeout=5)) as client:
    containers = client.containers.list(
        filters={"label": f"com.docker.compose.project={project}"}, sparse=True
    )
    assert containers and all(node.status == "running" for node in containers)
    for node in containers:
        stats = client.api.stats(node.id, stream=False, one_shot=True)
        assert "usage" in stats["memory_stats"]

    denied = (
        ("GET", f"/containers/{containers[0].id}/json"),
        ("GET", "/images/json"),
        ("GET", "/info"),
        ("POST", "/containers/create"),
    )
    for method, path in denied:
        with client.api.request(method, client.api._url(path)) as response:
            assert response.status_code == 403, (method, path, response.status_code)

print(
    f"Platform memory readable for {len(containers)} services. Inspect, image inventory and writes denied."
)
