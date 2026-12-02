"""Text normalization shared by citation checks (orchestrator classifier, document screening)."""

import re
import unicodedata

# Typographic punctuation that models routinely rewrite as ASCII when quoting.
_PUNCTUATION = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "′": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "″": '"',
        "«": '"',
        "»": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "−": "-",
        "…": "...",
        " ": " ",
    }
)


def normalize_for_match(text: str) -> str:
    """Verbatim-quote comparison: same words required; case, whitespace, Unicode compatibility
    forms and typographic quotes/dashes are ignored."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    return re.sub(r"\s+", " ", text).strip().casefold()
