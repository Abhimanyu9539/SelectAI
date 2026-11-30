"""The Celery app. Start a worker with `celery -A selectai.worker.celery_app worker --pool=solo` (Windows needs solo)."""

from celery import Celery
from celery.schedules import crontab

from selectai.config import get_settings

settings = get_settings()

celery_app = Celery("selectai", broker=settings.redis_url, backend=settings.redis_url,
                    include=["selectai.worker.tasks"])
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        # 02:00 UTC every night.
        "purge-expired": {"task": "selectai.purge_expired", "schedule": crontab(hour=2, minute=0)},
        # Every minute. One that waited longer is dropped, so they don't pile up while the worker is down or busy.
        "refresh-due-dashboards": {
            "task": "selectai.refresh_due_dashboards",
            "schedule": 60.0,
            "options": {"expires": 60},
        },
    },
)
