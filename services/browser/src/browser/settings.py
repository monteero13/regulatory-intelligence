from pathlib import Path

from common.settings import BaseServiceSettings


class BrowserSettings(BaseServiceSettings):
    service_name: str = "browser"
    artifacts_dir: Path
