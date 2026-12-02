from pathlib import Path

import pytest

from common.storage import ArtifactStore


def test_put_and_get_round_trip(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    ref = store.put("screenshots", "exec-1", "s1.png", b"png")
    assert ref == "artifact://screenshots/exec-1/s1.png"
    assert store.get(ref) == b"png"
    assert (tmp_path / "screenshots" / "exec-1" / "s1.png").exists()


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".hidden", "x" * 200])
def test_unsafe_components_rejected(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError):
        ArtifactStore(tmp_path).put("screenshots", "exec-1", name, b"x")


@pytest.mark.parametrize("ref", ["artifact://../../etc/passwd", "/etc/passwd", "file:///x"])
def test_get_rejects_escaping_references(tmp_path: Path, ref: str) -> None:
    with pytest.raises(ValueError):
        ArtifactStore(tmp_path).get(ref)
