"""Bounded PDF querying for agents (ADR 0013).

Tool semantics follow I-CAN-hack/pdf-mcp (https://github.com/I-CAN-hack/pdf-mcp, MIT License,
Copyright (c) 2026 I CAN Hack): get_pdf_info, get_table_of_contents (parent / max_level /
auto-trim), get_page_text (formats, header/footer cropping), get_page_image, search_text.
Adapted for this platform:
- documents are opened from a URL through the SSRF-guarded fetcher and referenced by
  `document_id` (SHA-256) instead of a local filename;
- every result is bounded (pages, characters, hits, DPI) so a document never floods a
  model's context window; the verbose "json" span format is not offered;
- search is case- AND accent-insensitive and snippets are verbatim.
Document text is untrusted data: callers must never treat it as instructions.
"""

import asyncio
import hashlib
import re
import sys
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from typing import Literal

import pymupdf
from pydantic import BaseModel, Field

from common.storage import ArtifactStore
from documents.download import DocumentFetcher
from documents.extraction import extract_pages

# Keep PyMuPDF diagnostics (e.g. OCR notices) off stdout.
pymupdf.set_messages(stream=sys.stderr)

DOCUMENT_ID = re.compile(r"^[0-9a-f]{64}$")
MAX_PAGES_PER_CALL = 10
MAX_TEXT_CHARS = 8_000
MAX_SEARCH_RESULTS = 50
MAX_CONTEXT_CHARS = 400
MAX_DPI = 200
TOC_AUTO_TRIM_THRESHOLD = 100
HEADER_FOOTER_MARGIN_PTS = 50
CACHE_SIZE = 16


class DocumentNotFound(Exception):
    pass


class DocumentInfo(BaseModel):
    document_id: str = Field(description="SHA-256 of the content; pass it to the other tools")
    url: str | None
    page_count: int
    title: str | None
    author: str | None
    is_encrypted: bool
    has_outline: bool
    total_chars: int


class TocEntry(BaseModel):
    level: int
    title: str
    page: int


class TableOfContents(BaseModel):
    total_entries: int
    entries: list[TocEntry]
    auto_trimmed_to_level: int | None = None
    hint: str | None = None
    error: str | None = None


class PageText(BaseModel):
    page: int
    text: str
    truncated: bool


class PageTextResult(BaseModel):
    document_id: str
    format: str
    pages: list[PageText]
    next_page: int | None = Field(description="Continue from this page, if any")


class SearchHit(BaseModel):
    page: int
    context: str = Field(description="Verbatim text around the match")


class SearchResult(BaseModel):
    query: str
    total_hits: int
    pages_with_hits: list[int]
    hits: list[SearchHit]
    truncated: bool


@dataclass(frozen=True)
class _Loaded:
    info: DocumentInfo
    pages: list[str]
    toc: list[TocEntry]


def fold(text: str) -> tuple[str, list[int]]:
    """Case- and accent-insensitive form plus a map from folded to original positions."""
    folded: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(text):
        for part in unicodedata.normalize("NFKD", char):
            if unicodedata.combining(part):
                continue
            for piece in part.casefold():
                folded.append(piece)
                positions.append(index)
    return "".join(folded), positions


def trim_toc(toc: list[TocEntry], parent: str | None, max_level: int | None) -> TableOfContents:
    """Parent filter, relative max_level and auto-trim (adapted from I-CAN-hack/pdf-mcp)."""
    base_level = 0
    if parent is not None:
        needle = parent.lower()
        index = next((i for i, e in enumerate(toc) if needle in e.title.lower()), None)
        if index is None:
            return TableOfContents(
                total_entries=0, entries=[], error=f"No TOC entry matching '{parent}'"
            )
        base_level = toc[index].level
        children = []
        for entry in toc[index + 1 :]:
            if entry.level <= base_level:
                break
            children.append(entry)
        toc = children
    if max_level is not None:
        toc = [e for e in toc if e.level <= base_level + max_level]

    result = TableOfContents(total_entries=len(toc), entries=toc)
    if max_level is None and len(toc) > TOC_AUTO_TRIM_THRESHOLD:
        levels = sorted({e.level for e in toc})
        best = levels[0]
        for level in levels:
            if sum(1 for e in toc if e.level <= level) <= TOC_AUTO_TRIM_THRESHOLD:
                best = level
            else:
                break
        trimmed = [e for e in toc if e.level <= best]
        result = TableOfContents(
            total_entries=len(trimmed),
            entries=trimmed,
            auto_trimmed_to_level=best - base_level,
            hint=(
                f"TOC has {len(toc)} entries; trimmed to level {best - base_level} "
                f"({len(trimmed)} entries). Use max_level or parent to narrow it."
            ),
        )
    return result


class PdfLibrary:
    def __init__(self, store: ArtifactStore, fetcher: DocumentFetcher, *, max_pages: int) -> None:
        self._store = store
        self._fetcher = fetcher
        self._max_pages = max_pages
        # ponytail: in-process LRU of extracted text; use a shared cache with several replicas.
        self._cache: OrderedDict[str, _Loaded] = OrderedDict()

    async def open_document(self, url: str) -> DocumentInfo:
        data = await self._fetcher.fetch(url)
        document_id = hashlib.sha256(data).hexdigest()
        self._store.put("documents", document_id, "document.pdf", data)
        return (await asyncio.to_thread(self._load, document_id, data, url)).info

    async def get_pdf_info(self, document_id: str) -> DocumentInfo:
        return (await self._get(document_id)).info

    async def get_table_of_contents(
        self, document_id: str, parent: str | None = None, max_level: int | None = None
    ) -> TableOfContents:
        return trim_toc((await self._get(document_id)).toc, parent, max_level)

    async def get_page_text(
        self,
        document_id: str,
        start_page: int = 1,
        end_page: int | None = None,
        format: Literal["text", "markdown"] = "text",
        include_headers_footers: bool = True,
        max_chars: int = 4_000,
    ) -> PageTextResult:
        loaded = await self._get(document_id)
        count = loaded.info.page_count
        if not 1 <= start_page <= count:
            raise ValueError(f"start_page must be between 1 and {count}")
        end = min(
            max(end_page or start_page, start_page), count, start_page + MAX_PAGES_PER_CALL - 1
        )
        numbers = list(range(start_page, end + 1))
        if format == "text" and include_headers_footers:
            texts = [loaded.pages[n - 1] for n in numbers]
        else:
            texts = await asyncio.to_thread(
                self._render_text, document_id, numbers, format, include_headers_footers
            )
        budget = min(max(max_chars, 200), MAX_TEXT_CHARS)
        pages: list[PageText] = []
        for number, text in zip(numbers, texts, strict=True):
            if budget <= 0:
                break
            pages.append(PageText(page=number, text=text[:budget], truncated=len(text) > budget))
            budget -= len(text)
        last = pages[-1].page if pages else start_page - 1
        return PageTextResult(
            document_id=document_id,
            format=format,
            pages=pages,
            next_page=last + 1 if last < count else None,
        )

    async def get_page_image(self, document_id: str, page: int = 1, dpi: int = 150) -> bytes:
        loaded = await self._get(document_id)
        if not 1 <= page <= loaded.info.page_count:
            raise ValueError(f"page must be between 1 and {loaded.info.page_count}")
        return await asyncio.to_thread(
            self._render_png, document_id, page, min(max(dpi, 36), MAX_DPI)
        )

    async def search_text(
        self, document_id: str, query: str, context_chars: int = 100, max_results: int = 20
    ) -> SearchResult:
        loaded = await self._get(document_id)
        needle, _ = fold(query.strip())
        if not needle:
            raise ValueError("query must not be empty")
        radius = min(max(context_chars, 0), MAX_CONTEXT_CHARS)
        limit = min(max(max_results, 1), MAX_SEARCH_RESULTS)
        hits: list[SearchHit] = []
        pages: list[int] = []
        total = 0
        for number, text in enumerate(loaded.pages, start=1):
            folded, positions = fold(text)
            start = folded.find(needle)
            if start >= 0:
                pages.append(number)
            while start >= 0:
                total += 1
                if len(hits) < limit:
                    begin = positions[start]
                    finish = positions[min(start + len(needle), len(positions)) - 1] + 1
                    context = text[max(begin - radius, 0) : finish + radius]
                    hits.append(SearchHit(page=number, context=context))
                start = folded.find(needle, start + 1)
        return SearchResult(
            query=query,
            total_hits=total,
            pages_with_hits=pages,
            hits=hits,
            truncated=total > len(hits),
        )

    async def _get(self, document_id: str) -> _Loaded:
        if not DOCUMENT_ID.match(document_id):
            raise DocumentNotFound("document_id must be the 64-char SHA-256 from open_document")
        if document_id in self._cache:
            self._cache.move_to_end(document_id)
            return self._cache[document_id]
        return await asyncio.to_thread(self._load, document_id, self._bytes(document_id), None)

    def _bytes(self, document_id: str) -> bytes:
        try:
            return self._store.get(f"artifact://documents/{document_id}/document.pdf")
        except FileNotFoundError as exc:
            raise DocumentNotFound(f"unknown document {document_id}; call open_document") from exc

    def _load(self, document_id: str, data: bytes, url: str | None) -> _Loaded:
        pages, metadata = extract_pages(data, self._max_pages)
        with pymupdf.open(stream=data, filetype="pdf") as document:
            toc = [
                TocEntry(level=int(level), title=str(title).strip(), page=int(page))
                for level, title, page in document.get_toc(simple=True)
            ]
            encrypted = bool(document.is_encrypted)
        loaded = _Loaded(
            info=DocumentInfo(
                document_id=document_id,
                url=url,
                page_count=len(pages),
                title=metadata.get("title") or None,
                author=metadata.get("author") or None,
                is_encrypted=encrypted,
                has_outline=bool(toc),
                total_chars=sum(len(p.text) for p in pages),
            ),
            pages=[p.text for p in pages],
            toc=toc,
        )
        self._cache[document_id] = loaded
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return loaded

    def _render_text(
        self, document_id: str, numbers: list[int], format: str, include_headers_footers: bool
    ) -> list[str]:
        with pymupdf.open(stream=self._bytes(document_id), filetype="pdf") as document:
            clips = {}
            for number in numbers:
                rect = document[number - 1].rect
                clips[number] = (
                    None
                    if include_headers_footers
                    else pymupdf.Rect(
                        rect.x0,
                        rect.y0 + HEADER_FOOTER_MARGIN_PTS,
                        rect.x1,
                        rect.y1 - HEADER_FOOTER_MARGIN_PTS,
                    )
                )
            if format == "markdown":
                for number, clip in clips.items():
                    if clip is not None:
                        document[number - 1].set_cropbox(clip)
                return [
                    str(document.to_markdown(pages=[n - 1], show_progress=False)) for n in numbers
                ]
            return [str(document[n - 1].get_text("text", clip=clips[n])) for n in numbers]

    def _render_png(self, document_id: str, page: int, dpi: int) -> bytes:
        with pymupdf.open(stream=self._bytes(document_id), filetype="pdf") as document:
            png: bytes = document[page - 1].get_pixmap(dpi=dpi).tobytes("png")
        return png
