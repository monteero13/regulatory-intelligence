import pytest
from documents_pdfs import make_pdf

from documents.extraction import (
    Chunk,
    Page,
    UnsupportedPdf,
    chunk_pages,
    extract_pages,
    select_chunks,
)


def test_extracts_text_per_page_with_page_numbers() -> None:
    pages, _ = extract_pages(make_pdf(["Scope of the regulation", "NOx limit: 3 mg/m3"]), 10)
    assert [p.number for p in pages] == [1, 2]
    assert "NOx limit: 3 mg/m3" in pages[1].text


def test_encrypted_pdf_is_unsupported() -> None:
    with pytest.raises(UnsupportedPdf, match="encrypted"):
        extract_pages(make_pdf(["secret"], password="pw"), 10)


def test_page_limit_enforced() -> None:
    with pytest.raises(UnsupportedPdf, match="exceed"):
        extract_pages(make_pdf(["a", "b", "c"]), 2)


def test_corrupt_pdf_is_unsupported() -> None:
    with pytest.raises(UnsupportedPdf):
        extract_pages(b"%PDF-1.7\nnot really a pdf", 10)


def test_chunks_group_pages_and_keep_references() -> None:
    pages = [Page(1, "a" * 40), Page(2, "b" * 40), Page(3, ""), Page(4, "c" * 40)]
    chunks = chunk_pages(pages, max_chars=100)
    assert [(c.first_page, c.last_page) for c in chunks] == [(1, 2), (4, 4)]
    assert "[page 2]" in chunks[0].text


def test_long_page_is_split_but_keeps_its_page_number() -> None:
    chunks = chunk_pages([Page(7, "x" * 250)], max_chars=100)
    assert len(chunks) == 3
    assert all(c.pages == [7] for c in chunks)


def _chunks(*texts: str) -> list[Chunk]:
    return [Chunk(i, i + 1, i + 1, t) for i, t in enumerate(texts)]


def test_selection_keeps_first_chunk_and_term_bearing_chunks() -> None:
    chunks = _chunks("Title and scope", "unrelated", "NOx limit for gas boilers", "NOx NOx")
    selected, complete = select_chunks(chunks, ["NOx", "gas boilers"], limit=3)
    assert [c.index for c in selected] == [0, 2, 3]
    assert complete


def test_selection_reports_incomplete_coverage() -> None:
    chunks = _chunks("Title", "NOx a", "NOx b", "NOx c")
    selected, complete = select_chunks(chunks, ["NOx"], limit=2)
    assert len(selected) == 2
    assert not complete


def test_selection_without_terms_takes_first_chunks() -> None:
    selected, complete = select_chunks(_chunks("a", "b", "c"), [], limit=2)
    assert [c.index for c in selected] == [0, 1]
    assert not complete
