"""Artifact storage (screenshots, PDFs, extracted text). Local filesystem now, S3-compatible later.

References look like `artifact://<kind>/<execution_id>/<name>` and never expose host paths.
"""

import re
from pathlib import Path

SCHEME = "artifact://"
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def put(self, kind: str, execution_id: str, name: str, data: bytes) -> str:
        for part in (kind, execution_id, name):
            if not _SAFE.match(part):
                raise ValueError(f"Unsafe artifact path component: {part!r}")
        path = self._root / kind / execution_id / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return f"{SCHEME}{kind}/{execution_id}/{name}"

    def get(self, ref: str) -> bytes:
        if not ref.startswith(SCHEME):
            raise ValueError(f"Not an artifact reference: {ref!r}")
        path = (self._root / ref.removeprefix(SCHEME)).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError(f"Artifact reference escapes storage root: {ref!r}")
        return path.read_bytes()
