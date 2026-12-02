"""Provider-agnostic chat model configuration (LangChain `init_chat_model`) with usage metrics."""

import time
from typing import Any, Self
from uuid import UUID

from langchain.chat_models import init_chat_model
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.outputs import ChatGeneration, LLMResult
from pydantic import Field, HttpUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from common.llm_audit import LLMAudit, Recorder
from common.metrics import LLM_CALLS, LLM_COST, LLM_SECONDS, LLM_TOKENS

AZURE_OPENAI = "azure_openai"


class LLMSettings(BaseSettings):
    """LLM_PROVIDER, LLM_MODEL, LLM_BASE_URL, LLM_API_KEY, ... The provider's LangChain
    integration package must be installed (langchain-openai covers openai and azure_openai).

    Azure OpenAI (LLM_PROVIDER=azure_openai): LLM_BASE_URL is the resource endpoint
    (https://<resource>.openai.azure.com/), LLM_API_VERSION is required, and
    LLM_DEPLOYMENT is the deployment name (defaults to LLM_MODEL).
    """

    model_config = SettingsConfigDict(
        env_prefix="LLM_", extra="ignore", frozen=True, env_ignore_empty=True
    )

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    base_url: HttpUrl | None = None
    api_key: SecretStr | None = None
    api_version: str | None = None
    deployment: str | None = None
    timeout_seconds: float = Field(default=60, gt=0, le=600)
    max_attempts: int = Field(default=2, ge=1, le=5)
    max_diff_chars: int = Field(default=12_000, ge=1_000, le=200_000)
    # Prices for the cost estimate (currency per 1K tokens); 0 = cost not tracked.
    input_cost_per_1k_tokens: float = Field(default=0, ge=0)
    output_cost_per_1k_tokens: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _azure_requirements(self) -> Self:
        if self.provider == AZURE_OPENAI:
            missing = [
                f"LLM_{name.upper()}"
                for name in ("base_url", "api_key", "api_version")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"azure_openai requires {', '.join(missing)}")
        return self

    @property
    def model_identifier(self) -> str:
        return f"{self.provider}:{self.deployment or self.model}"


class UsageMetrics(BaseCallbackHandler):
    """Counts calls, latency, tokens and estimated cost per model (ADR 0012)."""

    def __init__(self, model_id: str, input_cost_per_1k: float, output_cost_per_1k: float) -> None:
        self._model = model_id
        self._input_cost = input_cost_per_1k
        self._output_cost = output_cost_per_1k
        self._started: dict[UUID, float] = {}

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[Any], *, run_id: UUID, **kwargs: Any
    ) -> None:
        self._started[run_id] = time.monotonic()

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        self._observe(run_id, "ok")
        for generations in response.generations:
            for generation in generations:
                usage = (
                    getattr(generation.message, "usage_metadata", None)
                    if isinstance(generation, ChatGeneration)
                    else None
                )
                if usage:
                    self.record_tokens(usage.get("input_tokens", 0), usage.get("output_tokens", 0))

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._observe(run_id, "error")

    def record_tokens(self, input_tokens: int, output_tokens: int) -> None:
        LLM_TOKENS.labels(self._model, "input").inc(input_tokens)
        LLM_TOKENS.labels(self._model, "output").inc(output_tokens)
        cost = (input_tokens * self._input_cost + output_tokens * self._output_cost) / 1000
        if cost:
            LLM_COST.labels(self._model).inc(cost)

    def _observe(self, run_id: UUID, outcome: str) -> None:
        LLM_CALLS.labels(self._model, outcome).inc()
        started = self._started.pop(run_id, None)
        if started is not None:
            LLM_SECONDS.labels(self._model).observe(time.monotonic() - started)


def build_chat_model(
    settings: LLMSettings, *, service: str = "unknown", audit_recorder: Recorder | None = None
) -> BaseChatModel:
    """`audit_recorder` stores every prompt/response (ADR 0015); omitted -> metrics only."""
    usage = UsageMetrics(
        settings.model_identifier,
        settings.input_cost_per_1k_tokens,
        settings.output_cost_per_1k_tokens,
    )
    callbacks: list[BaseCallbackHandler] = [usage]
    if audit_recorder is not None:
        callbacks.append(LLMAudit(service, settings.model_identifier, audit_recorder))
    kwargs: dict[str, Any] = {"temperature": 0, "callbacks": callbacks}
    if settings.api_key is not None:
        kwargs["api_key"] = settings.api_key.get_secret_value()
    if settings.provider == AZURE_OPENAI:
        # For Azure, `base_url` means a full deployment URL; the resource URL is azure_endpoint.
        kwargs["azure_endpoint"] = str(settings.base_url)
        kwargs["api_version"] = settings.api_version
        kwargs["azure_deployment"] = settings.deployment or settings.model
    elif settings.base_url is not None:
        kwargs["base_url"] = str(settings.base_url)
    model = init_chat_model(settings.model, model_provider=settings.provider, **kwargs)
    if not isinstance(model, BaseChatModel):
        raise TypeError("init_chat_model returned a configurable model; pass a concrete model")
    return model
