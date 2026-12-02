from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseServiceSettings(BaseSettings):
    """Base configuration loaded from environment variables and validated at startup.

    Services subclass it, set a default `service_name` and add their own fields.
    """

    model_config = SettingsConfigDict(extra="ignore", frozen=True)

    service_name: str = Field(min_length=1)
    environment: Literal["dev", "test", "prod"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    readiness_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
