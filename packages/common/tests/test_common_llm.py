import pytest
from langchain_openai import AzureChatOpenAI
from pydantic import HttpUrl, SecretStr, ValidationError

from common.llm import LLMSettings, build_chat_model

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


def test_usage_metrics_callback_counts_calls_tokens_and_cost() -> None:
    from uuid import uuid4

    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, LLMResult
    from prometheus_client import REGISTRY

    from common.llm import UsageMetrics

    def value(name: str, **labels: str) -> float:
        return REGISTRY.get_sample_value(name, labels) or 0.0

    model = f"test:{uuid4().hex[:6]}"
    usage = UsageMetrics(model, input_cost_per_1k=1.0, output_cost_per_1k=2.0)
    run = uuid4()
    usage.on_chat_model_start({}, [], run_id=run)
    message = AIMessage(
        "ok", usage_metadata={"input_tokens": 1000, "output_tokens": 500, "total_tokens": 1500}
    )
    usage.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]), run_id=run)
    usage.on_llm_error(RuntimeError("x"), run_id=uuid4())

    assert value("ri_llm_calls_total", model=model, outcome="ok") == 1
    assert value("ri_llm_calls_total", model=model, outcome="error") == 1
    assert value("ri_llm_tokens_total", model=model, kind="input") == 1000
    assert value("ri_llm_tokens_total", model=model, kind="output") == 500
    assert value("ri_llm_cost_total", model=model) == 2.0  # 1000*1/1000 + 500*2/1000
    assert value("ri_llm_call_duration_seconds_count", model=model) == 1


def test_built_model_carries_usage_callback() -> None:
    from common.llm import UsageMetrics

    model = build_chat_model(_azure())
    assert any(isinstance(c, UsageMetrics) for c in (model.callbacks or []))  # type: ignore[union-attr]
