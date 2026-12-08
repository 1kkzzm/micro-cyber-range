"""Celery app: 3 queue tách biệt để attack dài không chặn provision.

    provision : provision/teardown/node_action  (cần quyền NET_ADMIN trên host)
    attacks   : run_attack, traffic             (docker exec, có thể chạy lâu)
    scoring   : run_checks, ingest IDS alerts   (định kỳ, nhanh)

Chạy (trong compose đã cấu hình sẵn):
    celery -A app.workers.celery_app worker -Q provision,attacks,scoring -B -c 4
(-B = nhúng beat vào worker để tiết kiệm RAM trên laptop 16GB)
"""

from __future__ import annotations

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "cyberrange",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.tasks.provision",
        "app.workers.tasks.attacks",
        "app.workers.tasks.defense",
        "app.workers.tasks.scoring",
        "app.workers.tasks.maintenance",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_acks_late=True,  # worker chết giữa chừng -> task được giao lại
    worker_prefetch_multiplier=1,
    task_track_started=True,
    result_expires=3600,
    task_routes={
        "app.workers.tasks.provision.*": {"queue": "provision"},
        "app.workers.tasks.attacks.*": {"queue": "attacks"},
        "app.workers.tasks.defense.*": {"queue": "attacks"},
        "app.workers.tasks.scoring.*": {"queue": "scoring"},
        "app.workers.tasks.maintenance.*": {"queue": "scoring"},
    },
    beat_schedule={
        "run-checks": {
            "task": "app.workers.tasks.scoring.run_checks_all",
            "schedule": float(settings.check_interval_seconds),
            "options": {"expires": settings.check_interval_seconds},
        },
        "run-campaigns": {
            "task": "app.workers.tasks.attacks.run_campaign_all",
            "schedule": float(settings.campaign_interval_seconds),
        },
        "defense-rounds": {
            "task": "app.workers.tasks.defense.schedule_defense_rounds",
            "schedule": 10.0,
            "options": {"queue": "attacks", "expires": 9.0},
        },
        "ingest-ids-alerts": {
            "task": "app.workers.tasks.maintenance.ingest_ids_alerts",
            "schedule": 5.0,
        },
        "recover-lab-jobs": {
            "task": "app.workers.tasks.provision.recover_lab_jobs",
            "schedule": 10.0,
            "options": {"queue": "scoring", "expires": 9.0},
        },
        "recover-traffic-requests": {
            "task": "app.workers.tasks.attacks.recover_traffic_requests",
            "schedule": 10.0,
            "options": {"queue": "scoring", "expires": 9.0},
        },
        "expire-sandboxes": {
            "task": "app.workers.tasks.maintenance.expire_sandboxes",
            "schedule": 60.0,
        },
        "cleanup-orphans": {
            "task": "app.workers.tasks.maintenance.cleanup_orphans",
            "schedule": 600.0,
        },
        "system-snapshot": {
            "task": "app.workers.tasks.maintenance.collect_system_snapshot",
            "schedule": 10.0,
        },
    },
)
