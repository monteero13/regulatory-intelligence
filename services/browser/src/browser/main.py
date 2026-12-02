from fastapi import FastAPI

from browser.settings import BrowserSettings
from common.app import create_app
from common.checks import writable_dir_check


def build_app(settings: BrowserSettings | None = None) -> FastAPI:
    settings = settings or BrowserSettings()  # values come from env
    return create_app(settings, {"artifacts": writable_dir_check(settings.artifacts_dir)})
