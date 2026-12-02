"""Provider-agnostic chat model configuration (LangChain `init_chat_model`)."""

from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMSettings(BaseSettings):
    """LLM_PROVIDER, LLM_MODEL, LLM_BASE_URL, LLM_API_KEY, ... The provider's LangChain
    integration package (e.g. langchain-openai) must be installed for the chosen provider."""

    model_config = SettingsConfigDict(
        env_prefix="LLM_", extra="ignore", frozen=True, env_ignore_empty=True
    )

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    base_url: HttpUrl | None = None
    api_key: SecretStr | None = None
    timeout_seconds: float = Field(default=60, gt=0, le=600)
    max_attempts: int = Field(default=2, ge=1, le=5)
    max_diff_chars: int = Field(default=12_000, ge=1_000, le=200_000)

    @property
    def model_identifier(self) -> str:
        return f"{self.provider}:{self.model}"


def build_chat_model(settings: LLMSettings) -> BaseChatModel:
    kwargs: dict[str, Any] = {"temperature": 0}
    if settings.base_url is not None:
        kwargs["base_url"] = str(settings.base_url)
    if settings.api_key is not None:
        kwargs["api_key"] = settings.api_key.get_secret_value()
    model = init_chat_model(settings.model, model_provider=settings.provider, **kwargs)
    if not isinstance(model, BaseChatModel):
        raise TypeError("init_chat_model returned a configurable model; pass a concrete model")
    return model
