from fastapi import FastAPI

from common.app import create_app
from common.checks import mongo_check, postgres_check, rabbitmq_check
from orchestrator.settings import OrchestratorSettings


def build_app(settings: OrchestratorSettings | None = None) -> FastAPI:
    settings = settings or OrchestratorSettings()  # values come from env
    return create_app(
        settings,
        {
            "mongodb": mongo_check(settings.mongodb_uri),
            "postgres": postgres_check(settings.postgres_dsn),
            "rabbitmq": rabbitmq_check(settings.rabbitmq_url),
        },
    )
