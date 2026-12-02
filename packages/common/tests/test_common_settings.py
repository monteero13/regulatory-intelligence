import pytest
from pydantic import ValidationError

from common.settings import BaseServiceSettings


class DemoSettings(BaseServiceSettings):
    service_name: str = "demo"
    mongodb_uri: str


def test_loads_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("MONGODB_URI", "mongodb://localhost:27017")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    settings = DemoSettings()
    assert settings.environment == "test"
    assert settings.log_level == "DEBUG"
    assert settings.mongodb_uri == "mongodb://localhost:27017"


def test_missing_required_value_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.delenv("MONGODB_URI", raising=False)
    with pytest.raises(ValidationError):
        DemoSettings()


def test_invalid_environment_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("MONGODB_URI", "mongodb://localhost:27017")
    with pytest.raises(ValidationError):
        DemoSettings()
