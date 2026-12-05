"""Start one Celery worker on this machine. Windows uses the solo pool."""

from app.celery_app import celery_app

if __name__ == "__main__":
    celery_app.worker_main(argv=["worker", "--loglevel=info", "--pool=solo"])
