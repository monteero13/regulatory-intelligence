"""PyMuPDF page-level extraction, page-preserving chunking and chunk selection (ADR 0010).

CPU-bound and synchronous: call from a worker thread.
"""

from dataclasses import dataclass

import pymupdf


class UnsupportedPdf(Exception):
    """Encrypted, corrupt, or over the page limit."""


@dataclass(frozen=True)
class Page:
    number: int  # 1-based
    text: str


@dataclass(frozen=True)
class Chunk:
    index: int
    first_page: int
    last_page: int
    text: str

    @property
    def pages(self) -> list[int]:
        return list(range(self.first_page, self.last_page + 1))


def extract_pages(data: bytes, max_pages: int) -> tuple[list[Page], dict[str, str]]:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several types for corrupt input
        raise UnsupportedPdf(f"cannot open PDF: {exc}") from exc
    with document:
        if document.needs_pass:
            raise UnsupportedPdf("encrypted PDF (password required)")
        if document.page_count > max_pages:
            raise UnsupportedPdf(f"{document.page_count} pages exceed the limit of {max_pages}")
        pages = [Page(i + 1, document[i].get_text()) for i in range(document.page_count)]
        metadata = {k: str(v) for k, v in (document.metadata or {}).items() if v}
    return pages, metadata


def chunk_pages(pages: list[Page], max_chars: int) -> list[Chunk]:
    """Groups whole pages up to max_chars; a longer page is split but keeps its page number."""
    chunks: list[Chunk] = []
    buffer: list[Page] = []

    def flush() -> None:
        if buffer:
            text = "\n".join(f"[page {p.number}]\n{p.text}" for p in buffer)
            chunks.append(Chunk(len(chunks), buffer[0].number, buffer[-1].number, text))
            buffer.clear()

    for page in pages:
        if not page.text.strip():
            continue
        if len(page.text) > max_chars:
            flush()
            for start in range(0, len(page.text), max_chars):
                piece = page.text[start : start + max_chars]
                chunks.append(
                    Chunk(len(chunks), page.number, page.number, f"[page {page.number}]\n{piece}")
                )
            continue
        if sum(len(p.text) for p in buffer) + len(page.text) > max_chars:
            flush()
        buffer.append(page)
    flush()
    return chunks


def select_chunks(chunks: list[Chunk], terms: list[str], limit: int) -> tuple[list[Chunk], bool]:
    """Chunks to send to the LLM and whether every term-bearing chunk is included.

    The first chunk (title, scope) is always included. Without terms, the first `limit` chunks.
    """
    if not chunks:
        return [], True
    needles = [t.casefold() for t in terms if t.strip()]
    if not needles:
        return chunks[:limit], len(chunks) <= limit
    scores = {c.index: sum(c.text.casefold().count(n) for n in needles) for c in chunks}
    hitting = sorted((c for c in chunks if scores[c.index] > 0), key=lambda c: -scores[c.index])
    chosen = {chunks[0].index, *(c.index for c in hitting[: max(limit - 1, 0)])}
    selected = [c for c in chunks if c.index in chosen][:limit]
    complete = all(c.index in chosen for c in hitting)
    return selected, complete
