import pytest

from common.text import normalize_for_match


@pytest.mark.parametrize(
    ("original", "quoted"),
    [
        ("titled “FURTHER CONSULTATION” on 20-Nov", 'titled "further consultation" on 20-nov'),
        ("the page’s main news list", "the page's main news list"),
        ("2026–2027 period — final", "2026-2027 period - final"),
        ("line one\n\n  line   two", "Line one line two"),
    ],
)
def test_typography_does_not_break_verbatim_quotes(original: str, quoted: str) -> None:
    assert normalize_for_match(quoted) in normalize_for_match(original)


def test_different_words_still_differ() -> None:
    original = normalize_for_match("SEMAKAN PENENTUAN NO.3 TAHUN 2003")
    assert normalize_for_match("SEMAKAN PENENTUAN PENENTUAN NO.3") not in original
