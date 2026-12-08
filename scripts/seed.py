"""Opt-in demo seed for routing, Web Security and CTF labs."""

from __future__ import annotations

import asyncio
import os
import secrets

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import utcnow
from app.db.session import AsyncSessionLocal
from app.models import Assignment, Scenario, User, UserRole
from app.services.scenario_service import challenges_from_topology, create_scenario
from orchestrator.topology import parse_topology

REFRESH = os.environ.get("CR_SEED_REFRESH") == "1"

STATIC_FIXTURE = ("example-3-node-ping", "examples/3-node-ping.yaml")
LINUX_FIXTURE = ("ospf-routing-monitor", "scenario-02-routing-monitor/topology.yaml")
FALLBACK_FIXTURE = ("ospf-routing", "examples/ospf-routing/topology.yaml")
CTF_FIXTURE = ("ctf-fundamentals", "scenario-03-ctf-fundamentals/topology.yaml")
WEB_FIXTURE = ("web-access-policy", "scenario-04-web-access-policy/topology.yaml")
EVIDENCE_FIXTURE = ("web-security-review", "scenario-05-web-security-evidence/topology.yaml")
SOC_FIXTURE = ("soc-incident-triage", "scenario-06-soc-incident-triage/topology.yaml")
TRAFFIC_FIXTURE = ("traffic-monitoring", "scenario-07-traffic-monitoring/topology.yaml")
ADVERSARY_FIXTURE = ("adversary-campaign", "scenario-10-adversary-campaign/topology.yaml")
MSF_FIXTURE = ("msf-ssh-payload", "scenario-11-msf-payload/topology.yaml")
DESKTOP_FIXTURE = ("managed-desktop-protocols", "examples/managed-desktop-protocols.yaml")
VM_FIXTURE = ("example-vm-node", "examples/vm-node.yaml")
VM_ROUTE_FIXTURE = ("vm-route-recovery", "scenario-08-vm-route-recovery/topology.yaml")

# Demo learning path: one topic per stage, ordered from fundamentals to defense.
LEARNING_TOPICS = {
    "example-3-node-ping": ("Fundamentals", 10),
    "ctf-fundamentals": ("Fundamentals", 20),
    "web-access-policy": ("Web Security", 30),
    "web-security-review": ("Web Security", 40),
    "ospf-routing-monitor": ("Network", 50),
    "ospf-routing": ("Network", 50),
    "vm-route-recovery": ("Network", 60),
    "soc-incident-triage": ("Defense", 70),
    "traffic-monitoring": ("Defense", 80),
    "adversary-campaign": ("Defense", 90),
    "msf-ssh-payload": ("Defense", 95),
    "managed-desktop-protocols": ("Platform", 100),
    "example-vm-node": ("Platform", 110),
}


def _refresh_scenario(scenario: Scenario, topology_yaml: str, topic: str, order: int) -> None:
    """CR_SEED_REFRESH=1: update an existing demo scenario in place.

    Used when the demo fixtures gained challenge metadata or a defense block;
    awards stay attached because challenge rows are matched by key.
    """
    topo = parse_topology(topology_yaml)
    scenario.topology_yaml = topology_yaml
    scenario.title = topo.metadata.title
    scenario.description = topo.metadata.description
    scenario.difficulty = topo.metadata.difficulty
    scenario.learning_topic = topic
    scenario.learning_order = order
    scenario.version += 1
    existing = {challenge.key: challenge for challenge in scenario.challenges}
    for incoming in challenges_from_topology(topo):
        keep = existing.get(incoming.key)
        if keep is None:
            incoming.first_published_at = utcnow() if scenario.is_published else None
            scenario.challenges.append(incoming)
            continue
        for attr in (
            "title",
            "description",
            "points",
            "type",
            "spec",
            "order",
            "category",
            "difficulty",
            "rating",
        ):
            setattr(keep, attr, getattr(incoming, attr))


async def seed() -> None:
    credentials: list[tuple[str, str]] = []
    async with AsyncSessionLocal() as db:
        accounts = {}
        for username, role in (
            ("teacher", UserRole.INSTRUCTOR),
            *((f"sv{i:02}", UserRole.STUDENT) for i in range(1, 5)),
        ):
            account = await db.scalar(select(User).where(User.username == username))
            if account and (account.role != role or not account.is_active):
                raise RuntimeError(
                    f"Existing demo username has incompatible role/status: {username}"
                )
            if account is None:
                password = secrets.token_urlsafe(18)
                account = User(
                    username=username,
                    email=f"{username}@demo.invalid",
                    password_hash=hash_password(password),
                    role=role,
                )
                db.add(account)
                credentials.append((username, password))
            accounts[username] = account
        await db.flush()
        teacher = accounts.pop("teacher")
        routing_fixture = (
            LINUX_FIXTURE if settings.network_driver == "linux-bridge" else FALLBACK_FIXTURE
        )
        fixtures = (
            STATIC_FIXTURE,
            routing_fixture,
            CTF_FIXTURE,
            WEB_FIXTURE,
            EVIDENCE_FIXTURE,
            SOC_FIXTURE,
        )
        if settings.network_driver == "linux-bridge":
            fixtures += (TRAFFIC_FIXTURE, ADVERSARY_FIXTURE)
        if settings.msf_enabled and settings.network_driver == "linux-bridge":
            fixtures += (MSF_FIXTURE,)
        if settings.desktop_enabled and settings.network_driver == "linux-bridge":
            fixtures += (DESKTOP_FIXTURE,)
        if settings.vm_enabled and settings.network_driver == "linux-bridge":
            fixtures += (VM_FIXTURE, VM_ROUTE_FIXTURE)
        for slug, relative_path in fixtures:
            source = settings.topologies_dir / relative_path
            topology_yaml = source.read_text(encoding="utf-8")
            topic, order = LEARNING_TOPICS.get(slug, ("General", 0))
            scenario = await db.scalar(
                select(Scenario)
                .options(selectinload(Scenario.challenges))
                .where(Scenario.slug == slug)
            )
            if scenario is None:
                scenario = await create_scenario(
                    db,
                    topology_yaml=topology_yaml,
                    author_id=teacher.id,
                    is_published=True,
                    assets_dir=str(source.parent.relative_to(settings.topologies_dir)),
                    base_dir=source.parent,
                    commit=False,
                    learning_topic=topic,
                    learning_order=order,
                )
            elif scenario.topology_yaml != topology_yaml or scenario.author_id != teacher.id:
                if not REFRESH:
                    raise RuntimeError(f"Existing scenario {slug} does not match the demo fixture")
                _refresh_scenario(scenario, topology_yaml, topic, order)
            else:
                scenario.learning_topic = topic
                scenario.learning_order = order
            for student in accounts.values():
                assigned = await db.scalar(
                    select(Assignment.id).where(
                        Assignment.scenario_id == scenario.id, Assignment.student_id == student.id
                    )
                )
                if assigned is None:
                    db.add(
                        Assignment(
                            scenario_id=scenario.id, student_id=student.id, assigned_by=teacher.id
                        )
                    )
        await db.commit()
    if credentials:
        print("New demo credentials (shown once):")
        for username, password in credentials:
            print(f"{username}: {password}")
    else:
        print("Demo accounts already exist; passwords left unchanged.")


if __name__ == "__main__":
    asyncio.run(seed())
