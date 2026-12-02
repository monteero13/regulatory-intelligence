from fastapi import FastAPI

from common.app import create_app
from common.checks import mongo_check, writable_dir_check
from documents.settings import DocumentsSettings


def build_app(settings: DocumentsSettings | None = None) -> FastAPI:
    settings = settings or DocumentsSettings()  # values come from env
    return create_app(
        settings,
        {
            "mongodb": mongo_check(settings.mongodb_uri),
            "artifacts": writable_dir_check(settings.artifacts_dir),
        },
    )
