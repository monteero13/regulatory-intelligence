from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from orchestrator.settings import OrchestratorSettings


def _settings(**overrides: Any) -> OrchestratorSettings:
    data: dict[str, Any] = {
        "environment": "test",
        "mongodb_uri": SecretStr("mongodb://unused"),
        "postgres_dsn": SecretStr("postgresql://unused"),
        "rabbitmq_url": SecretStr("amqp://unused"),
    }
    return OrchestratorSettings.model_validate(data | overrides)


def test_consumer_disabled_needs_no_knowledge_config() -> None:
    assert _settings().workflow_consumer_enabled is False


def test_enabled_consumer_requires_static_knowledge_path() -> None:
    with pytest.raises(ValidationError, match="KNOWLEDGE_STATIC_PATH"):
        _settings(workflow_consumer_enabled=True)


def test_mcp_knowledge_provider_is_not_implemented_yet() -> None:
    with pytest.raises(ValidationError, match="not implemented"):
        _settings(workflow_consumer_enabled=True, knowledge_provider="mcp")


def test_enabled_consumer_with_static_knowledge(tmp_path: Path) -> None:
    settings = _settings(workflow_consumer_enabled=True, knowledge_static_path=tmp_path / "k.json")
    assert settings.knowledge_provider == "static"
