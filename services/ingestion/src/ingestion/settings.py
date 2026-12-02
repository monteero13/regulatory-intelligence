from pydantic import SecretStr

from common.settings import BaseServiceSettings


class IngestionSettings(BaseServiceSettings):
    service_name: str = "ingestion"
    mongodb_uri: SecretStr
    rabbitmq_url: SecretStr
