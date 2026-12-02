from fastapi import FastAPI

from common.app import create_app
from common.checks import mongo_check, rabbitmq_check
from ingestion.settings import IngestionSettings


def build_app(settings: IngestionSettings | None = None) -> FastAPI:
    settings = settings or IngestionSettings()  # values come from env
    return create_app(
        settings,
        {
            "mongodb": mongo_check(settings.mongodb_uri),
            "rabbitmq": rabbitmq_check(settings.rabbitmq_url),
        },
    )
