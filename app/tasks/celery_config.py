"""Celery task registry, routing topology, and periodic beat schedule."""

from celery.schedules import crontab

TASK_MODULES = ("app.tasks.cleanup_tasks",)

TASK_ROUTES = {
    "app.tasks.cleanup_tasks.*": {"queue": "default"},
}

BEAT_SCHEDULE = {
    "cleanup-tmp-objects": {
        "task": "app.tasks.cleanup_tasks.cleanup_tmp_objects",
        "schedule": crontab(hour=3, minute=30),
    },
}
