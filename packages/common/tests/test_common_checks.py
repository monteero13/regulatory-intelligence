import asyncio
from pathlib import Path

import pytest

from common.checks import writable_dir_check


def test_writable_dir_passes(tmp_path: Path) -> None:
    asyncio.run(writable_dir_check(tmp_path)())


def test_missing_dir_fails(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        asyncio.run(writable_dir_check(tmp_path / "missing")())
