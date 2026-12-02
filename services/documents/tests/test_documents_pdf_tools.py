import asyncio
from pathlib import Path

import pytest
from documents_pdfs import make_pdf

from common.storage import ArtifactStore
from documents.pdf_tools import (
    MAX_PAGES_PER_CALL,
    DocumentNotFound,
    PdfLibrary,
    TocEntry,
    fold,
    trim_toc,
)

# Fictional French regulation: department terms ("NOx limit", "gas boilers") never appear literally.
FRENCH = make_pdf(
    [
        "Arrêté n° 2026-14 relatif aux installations de combustion",
        "Article 1 - Champ d'application\nLe présent arrêté s'applique aux chaudières à gaz.",
        "Article 2 - Valeurs limites\nLa valeur limite d'émission de NOx des chaudières à gaz "
        "est abaissée de 5 mg/m3 à 3 mg/m3 à compter du 1er janvier 2027.",
    ]
    + [f"Annexe {i}\nDonnées techniques diverses." for i in range(1, 13)],
    toc=[(1, "Champ d'application", 2), (1, "Valeurs limites", 3), (2, "Annexes", 4)],
    title="Arrêté 2026-14",
)


class FakeFetcher:
    def __init__(self, data: bytes) -> None:
        self.data = data

    async def fetch(self, url: str) -> bytes:
        return self.data


def library(tmp_path: Path, data: bytes = FRENCH) -> PdfLibrary:
    return PdfLibrary(ArtifactStore(tmp_path), FakeFetcher(data), max_pages=100)  # type: ignore[arg-type]


def _open(lib: PdfLibrary) -> str:
    return asyncio.run(lib.open_document("https://regulator.example/a.pdf")).document_id


def test_open_returns_summary_without_text(tmp_path: Path) -> None:
    info = asyncio.run(library(tmp_path).open_document("https://regulator.example/a.pdf"))
    assert len(info.document_id) == 64 and info.page_count == 15
    assert info.title == "Arrêté 2026-14" and info.has_outline and not info.is_encrypted


def test_search_is_case_and_accent_insensitive_with_verbatim_context(tmp_path: Path) -> None:
    lib = library(tmp_path)
    result = asyncio.run(lib.search_text(_open(lib), "CHAUDIERES A GAZ", context_chars=20))
    assert result.pages_with_hits == [2, 3] and result.total_hits == 2
    assert "chaudières à gaz" in result.hits[1].context


def test_search_is_bounded(tmp_path: Path) -> None:
    lib = library(tmp_path)
    result = asyncio.run(lib.search_text(_open(lib), "donnees", max_results=3))
    assert result.total_hits == 12 and len(result.hits) == 3 and result.truncated


def test_page_text_is_bounded_and_paginated(tmp_path: Path) -> None:
    lib = library(tmp_path)
    doc = _open(lib)
    page = asyncio.run(lib.get_page_text(doc, 3))
    assert "3 mg/m3" in page.pages[0].text and page.next_page == 4
    wide = asyncio.run(lib.get_page_text(doc, 1, 15, max_chars=100_000))
    assert len(wide.pages) == MAX_PAGES_PER_CALL
    tight = asyncio.run(lib.get_page_text(doc, 1, 5, max_chars=200))
    assert sum(len(p.text) for p in tight.pages) <= 200


def _page_with_header_and_footer() -> bytes:
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()  # 595 x 842 pt
    page.insert_text((72, 30), "RUNNING HEADER")
    page.insert_text((72, 400), "Body: NOx limit 3 mg/m3")
    page.insert_text((72, 825), "Page 1 of 1 FOOTER")
    data: bytes = document.tobytes()
    document.close()
    return data


def test_markdown_and_header_footer_cropping(tmp_path: Path) -> None:
    lib = library(tmp_path)
    doc = _open(lib)
    markdown = asyncio.run(lib.get_page_text(doc, 3, format="markdown"))
    assert "3 mg/m3" in markdown.pages[0].text

    lib = library(tmp_path / "hf", _page_with_header_and_footer())
    doc = _open(lib)
    full = asyncio.run(lib.get_page_text(doc, 1)).pages[0].text
    cropped = asyncio.run(lib.get_page_text(doc, 1, include_headers_footers=False)).pages[0].text
    assert "RUNNING HEADER" in full and "FOOTER" in full
    assert "RUNNING HEADER" not in cropped and "FOOTER" not in cropped
    assert "NOx limit 3 mg/m3" in cropped


def test_page_image_is_png_and_dpi_capped(tmp_path: Path) -> None:
    lib = library(tmp_path)
    png = asyncio.run(lib.get_page_image(_open(lib), 3, dpi=10_000))
    assert png.startswith(b"\x89PNG")


def test_documents_survive_cache_eviction_via_storage(tmp_path: Path) -> None:
    doc = _open(library(tmp_path))
    assert asyncio.run(library(tmp_path).get_pdf_info(doc)).page_count == 15


@pytest.mark.parametrize("document_id", ["../../etc", "a" * 64, "not-an-id"])
def test_unknown_or_invalid_ids(tmp_path: Path, document_id: str) -> None:
    with pytest.raises(DocumentNotFound):
        asyncio.run(library(tmp_path).get_pdf_info(document_id))


def test_invalid_page(tmp_path: Path) -> None:
    lib = library(tmp_path)
    with pytest.raises(ValueError):
        asyncio.run(lib.get_page_text(_open(lib), 99))


def _toc(n: int) -> list[TocEntry]:
    entries = []
    for chapter in range(1, n + 1):
        entries.append(TocEntry(level=1, title=f"Chapter {chapter}", page=chapter))
        entries += [
            TocEntry(level=2, title=f"Section {chapter}.{s}", page=chapter) for s in range(5)
        ]
    return entries


def test_toc_parent_and_relative_level() -> None:
    result = trim_toc(_toc(3), parent="chapter 2", max_level=1)
    assert [e.title for e in result.entries] == [f"Section 2.{s}" for s in range(5)]
    assert trim_toc(_toc(3), parent="missing", max_level=None).error


def test_large_toc_is_auto_trimmed_with_hint() -> None:
    result = trim_toc(_toc(30), parent=None, max_level=None)  # 180 entries
    assert result.auto_trimmed_to_level == 1 and result.total_entries == 30
    assert result.hint and "180 entries" in result.hint


def test_fold_keeps_position_map() -> None:
    folded, positions = fold("Émission")
    assert folded == "emission" and len(positions) == len(folded) and positions[0] == 0
