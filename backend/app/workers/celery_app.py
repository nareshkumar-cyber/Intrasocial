from celery import Celery
from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "intrasocial_workers",
    broker=settings.celery_broker_url or "redis://localhost:6379/1",
    backend=settings.celery_result_backend or "redis://localhost:6379/2",
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


@celery_app.task(name="intrasocial.ping")
def worker_ping() -> dict:
    return {"status": "ok", "worker": "intrasocial"}
