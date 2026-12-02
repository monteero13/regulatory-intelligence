import pytest

from contracts import ClassificationStatus
from orchestrator.domain import ChangeInput
from orchestrator.noise import changed_fragments, evaluate, to_result


def _change(diff: str | None, truncated: bool = False) -> ChangeInput:
    return ChangeInput(
        change_id="c1", source_url="https://www.example.gov/x", diff=diff, diff_truncated=truncated
    )


PATCH_HEADERS = "+++ Main content\n@@ -10,5 +10,5 @@\n context line\n"


def test_changed_fragments_ignores_headers_and_context() -> None:
    patch = PATCH_HEADERS + "-old text\n+new text\n"
    assert changed_fragments(patch) == ["old text", "new text"]


@pytest.mark.parametrize(
    "patch",
    [
        "-1.234 visitors\n+1.240 visitors\n",
        "-Visitas: 1200\n+Visitas: 1201\n",
        "-© 2025 Ministry of Energy\n+© 2026 Ministry of Energy\n",
        "+We use cookies. Accept all cookies to continue\n",
        "-Last updated: 01/11/2026\n+Last updated: 02/12/2026\n",
        "-https://x.gov/?utm_source=a\n+https://x.gov/?utm_source=b\n",
    ],
)
def test_pure_noise_is_technical_noise(patch: str) -> None:
    verdict = evaluate(_change(PATCH_HEADERS + patch))
    assert verdict.is_noise
    result = to_result(verdict)
    assert result.status == ClassificationStatus.TECHNICAL_NOISE
    assert result.evidence
    assert result.classifier == "noise_filter/v1"


@pytest.mark.parametrize(
    "patch",
    [
        # A bare number may be a regulatory threshold: never noise.
        "-5 mg/m3\n+3 mg/m3\n",
        "-2025\n+2026\n",
        # Regulatory text mentioning cookies/consent/visitors is not a banner or counter.
        "+Operators shall obtain consent before processing cookies data.\n",
        "+Visitors to the facility must wear protective equipment.\n",
        # Noise mixed with a substantive change is not noise.
        "-© 2025 Ministry\n+© 2026 Ministry\n+New emission limit for boilers\n",
    ],
)
def test_substantive_changes_are_not_noise(patch: str) -> None:
    verdict = evaluate(_change(PATCH_HEADERS + patch))
    assert not verdict.is_noise
    assert verdict.reason == "substantive_change"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_change(None), "no_diff_available"),
        (_change("-© 2025\n+© 2026\n", truncated=True), "diff_truncated"),
        (_change(PATCH_HEADERS), "no_text_changes"),
        (_change("+   \n-\n"), "no_text_changes"),
    ],
)
def test_undecidable_changes_go_to_classification(change: ChangeInput, reason: str) -> None:
    verdict = evaluate(change)
    assert not verdict.is_noise
    assert verdict.reason == reason


def test_non_noise_verdict_cannot_become_noise_result() -> None:
    with pytest.raises(ValueError):
        to_result(evaluate(_change(None)))
