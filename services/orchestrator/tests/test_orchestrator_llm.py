import pytest
from langchain_openai import AzureChatOpenAI
from pydantic import HttpUrl, SecretStr, ValidationError

from orchestrator.llm import LLMSettings, build_chat_model

ENDPOINT = HttpUrl("https://my-resource.openai.azure.com/")


def _azure(**overrides: object) -> LLMSettings:
    data: dict[str, object] = {
        "provider": "azure_openai",
        "model": "gpt-x",
        "base_url": ENDPOINT,
        "api_key": SecretStr("k"),
        "api_version": "2024-10-21",
    }
    return LLMSettings.model_validate(data | overrides)


def test_azure_maps_endpoint_version_and_deployment() -> None:
    model = build_chat_model(_azure(deployment="regulatory-gpt"))
    assert isinstance(model, AzureChatOpenAI)
    assert model.azure_endpoint == str(ENDPOINT)
    assert model.openai_api_version == "2024-10-21"
    assert model.deployment_name == "regulatory-gpt"
    assert model.temperature == 0


def test_azure_deployment_defaults_to_model() -> None:
    settings = _azure()
    model = build_chat_model(settings)
    assert isinstance(model, AzureChatOpenAI)
    assert model.deployment_name == "gpt-x"
    assert settings.model_identifier == "azure_openai:gpt-x"


@pytest.mark.parametrize("missing", ["base_url", "api_key", "api_version"])
def test_azure_requires_endpoint_key_and_version(missing: str) -> None:
    with pytest.raises(ValidationError, match=f"LLM_{missing.upper()}"):
        _azure(**{missing: None})


def test_azure_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "LLM_PROVIDER": "azure_openai",
        "LLM_MODEL": "gpt-x",
        "LLM_BASE_URL": str(ENDPOINT),
        "LLM_API_KEY": "k",
        "LLM_API_VERSION": "2024-10-21",
        "LLM_DEPLOYMENT": "",
    }.items():
        monkeypatch.setenv(name, value)
    settings = LLMSettings()
    assert settings.deployment is None
    assert settings.api_key is not None
