from pydantic import SecretStr

from common.settings import BaseServiceSettings


class OrchestratorSettings(BaseServiceSettings):
    service_name: str = "orchestrator"
    mongodb_uri: SecretStr
    postgres_dsn: SecretStr
    rabbitmq_url: SecretStr
