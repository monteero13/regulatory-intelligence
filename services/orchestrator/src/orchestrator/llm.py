"""Provider-agnostic chat model configuration (LangChain `init_chat_model`)."""

from typing import Any, Self

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import Field, HttpUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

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


def build_chat_model(settings: LLMSettings) -> BaseChatModel:
    kwargs: dict[str, Any] = {"temperature": 0}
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
