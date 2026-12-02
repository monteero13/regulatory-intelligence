"""Regenerates the fixture site's PDFs (tests/fixtures/sites/regulator/docs).

    uv run python scripts/make_fixture_pdfs.py

Small, deterministic and clearly fictional documents used by integration tests.
"""

from pathlib import Path

import pymupdf

DOCS = Path(__file__).parents[1] / "tests" / "fixtures" / "sites" / "regulator" / "docs"

PDFS = {
    "amendment-2026-14.pdf": [
        "Example Regulator - Amendment 2026/14 (FICTIONAL TEST DOCUMENT)\n\n"
        "Scope: combustion plants with a rated thermal input above 1 MW.",
        "Article 2 - Emission limits\n\n"
        "The NOx limit for gas boilers is reduced from 5 mg/m3 to 3 mg/m3.\n"
        "New plants must comply from 1 January 2027; existing plants from 1 January 2029.\n"
        "See Annex I for measurement methods.",
    ],
    "guidance-annex-1.pdf": [
        "Annex I - Measurement methods (FICTIONAL TEST DOCUMENT)\n\n"
        "Operators of gas boilers must report NOx measurements quarterly.",
    ],
    "guidance-annex-2.pdf": [
        "Annex II - Reporting template (FICTIONAL TEST DOCUMENT)\n\n"
        "Contact details, office opening hours and the address of the regulator.",
    ],
}


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    for name, pages in PDFS.items():
        document = pymupdf.open()
        for text in pages:
            document.new_page().insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=10)
        document.set_metadata({"title": name, "producer": "fixture generator"})
        (DOCS / name).write_bytes(document.tobytes(garbage=4, deflate=True))
        document.close()
        print(f"wrote {DOCS / name}")


if __name__ == "__main__":
    main()
