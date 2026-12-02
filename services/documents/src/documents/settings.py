from pathlib import Path

from pydantic import SecretStr

from common.settings import BaseServiceSettings


class DocumentsSettings(BaseServiceSettings):
    service_name: str = "documents"
    mongodb_uri: SecretStr
    artifacts_dir: Path
