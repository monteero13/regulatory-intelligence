"""Deterministic candidate extraction and scoring from an accessibility snapshot. Pure functions.

Snapshot lines look like (Playwright MCP v0.0.86):
    - button "View amendment details" [ref=e6]
    - 'button "Phase 1: 2027" [ref=e10]'        (YAML-quoted when the name has a colon)
    - link "Read the full guidance" [ref=e19] [cursor=pointer]:
      - /url: /detail.html
A button nested under an `img` (e.g. an SVG diagram) is a diagram element.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".ods", ".rtf"}
TRACKING_PARAMS = re.compile(r"^(utm_.*|gclid|fbclid|_ga|_gl)$", re.IGNORECASE)
_NODE = re.compile(
    r"^(?P<indent>\s*)- '?(?P<role>[a-z]+) \"(?P<name>[^\"]*)\"(?P<attrs>.*?)'?:?\s*$"
)
_REF = re.compile(r"\[ref=(e\d+)\]")
_URL = re.compile(r"^\s*- /url: (?P<url>\S+)\s*$")
_WORD = re.compile(r"[\w/.-]{3,}", re.UNICODE)


class CandidateKind(StrEnum):
    MODAL_TRIGGER = "MODAL_TRIGGER"
    DIAGRAM_ELEMENT = "DIAGRAM_ELEMENT"
    LINK = "LINK"


@dataclass(frozen=True)
class Candidate:
    kind: CandidateKind
    name: str
    ref: str
    url: str | None = None  # absolute, canonical (links only)


def canonical_url(url: str, base: str | None = None) -> str:
    """Absolute URL with lowercase scheme/host, no fragment, default port or tracking params."""
    parts = urlsplit(urljoin(base or "", url))
    host = (parts.hostname or "").lower()
    port = parts.port
    if port and not (
        (parts.scheme == "http" and port == 80) or (parts.scheme == "https" and port == 443)
    ):
        host = f"{host}:{port}"
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not TRACKING_PARAMS.match(k)])
    return urlunsplit((parts.scheme.lower(), host, parts.path or "/", query, ""))


def same_site(url: str, source_url: str) -> bool:
    return urlsplit(url).hostname == urlsplit(source_url).hostname


def is_document(url: str) -> bool:
    return PurePosixPath(urlsplit(url).path).suffix.lower() in DOCUMENT_EXTENSIONS


def extract_candidates(snapshot: str, page_url: str) -> list[Candidate]:
    candidates: list[Candidate] = []
    img_indents: list[int] = []  # indentation of open `img` ancestors
    pending_link: tuple[str, str] | None = None  # (name, ref) waiting for its /url child
    for line in snapshot.splitlines():
        url_match = _URL.match(line)
        if url_match and pending_link:
            name, ref = pending_link
            url = canonical_url(url_match["url"], page_url)
            candidates.append(Candidate(CandidateKind.LINK, name, ref, url))
            pending_link = None
            continue
        node = _NODE.match(line)
        if node is None:
            continue
        indent = len(node["indent"])
        img_indents = [i for i in img_indents if i < indent]
        ref_match = _REF.search(node["attrs"])
        role, name = node["role"], node["name"].strip()
        if role == "img":
            img_indents.append(indent)
        elif role == "button" and ref_match and name:
            kind = CandidateKind.DIAGRAM_ELEMENT if img_indents else CandidateKind.MODAL_TRIGGER
            candidates.append(Candidate(kind, name, ref_match.group(1)))
        elif role == "link" and ref_match and name:
            pending_link = (name, ref_match.group(1))
    return candidates


# Function words never count as a match (EN/ES/FR/MS): "the" in a hint must not select
# "Read the full guidance".
STOPWORDS = frozenset(
    """the and for with from that this are was were has have new not all any its into our
    your their more read view see click here page pdf
    los las del por con para una que sus como más sobre
    les des pour avec dans une sur par aux est sont
    dan yang untuk dengan dari pada ini itu bagi oleh""".split()
)


def _tokens(text: str) -> set[str]:
    return {w.lower().strip(".-/") for w in _WORD.findall(text)} - {""} - STOPWORDS


def score(candidate: Candidate, hints: list[str]) -> float:
    """Share of the candidate's words that appear in the changed text (0..1)."""
    name_tokens = _tokens(candidate.name)
    if not name_tokens:
        return 0.0
    hint_tokens = set().union(*(_tokens(h) for h in hints)) if hints else set()
    return len(name_tokens & hint_tokens) / len(name_tokens)


def rank(candidates: list[Candidate], hints: list[str]) -> list[tuple[Candidate, float]]:
    scored = [(c, score(c, hints)) for c in candidates]
    return sorted((s for s in scored if s[1] > 0), key=lambda s: s[1], reverse=True)
