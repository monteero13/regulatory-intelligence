import pytest

from browser.candidates import (
    Candidate,
    CandidateKind,
    canonical_url,
    extract_candidates,
    is_document,
    rank,
    same_site,
)

# Real browser_snapshot output for the fixture site index.html (Playwright MCP v0.0.86)
SNAPSHOT = """- generic [active] [ref=e1]:
  - heading "Emission limits for combustion plants" [level=1] [ref=e2]
  - paragraph [ref=e3]: Test fixture for browser investigation (modal, diagram, dedicated page).
  - generic [ref=e4]:
    - heading "Amendment 2026/14" [level=2] [ref=e5]
    - button "View amendment details" [ref=e6]
  - generic [ref=e7]:
    - heading "Compliance timeline" [level=2] [ref=e8]
    - img "Compliance timeline diagram" [ref=e9]:
      - 'button "Phase 1: 2027" [ref=e10]'
      - 'button "Phase 2: 2029" [ref=e13]'
    - paragraph [ref=e16]
  - generic [ref=e17]:
    - heading "Guidance" [level=2] [ref=e18]
    - link "Read the full implementation guidance" [ref=e19] [cursor=pointer]:
      - /url: /detail.html
"""
PAGE = "http://regulator/index.html"


def test_extracts_modal_trigger_diagram_elements_and_links() -> None:
    assert extract_candidates(SNAPSHOT, PAGE) == [
        Candidate(CandidateKind.MODAL_TRIGGER, "View amendment details", "e6"),
        Candidate(CandidateKind.DIAGRAM_ELEMENT, "Phase 1: 2027", "e10"),
        Candidate(CandidateKind.DIAGRAM_ELEMENT, "Phase 2: 2029", "e13"),
        Candidate(
            CandidateKind.LINK,
            "Read the full implementation guidance",
            "e19",
            "http://regulator/detail.html",
        ),
    ]


def test_rank_prefers_candidates_matching_changed_text() -> None:
    candidates = extract_candidates(SNAPSHOT, PAGE)
    ranked = rank(candidates, ["New amendment details published", "Phase 1: 2027 deadline"])
    names = [c.name for c, _ in ranked]
    assert set(names[:2]) == {"Phase 1: 2027", "View amendment details"}  # both full matches
    assert "Phase 2: 2029" in names  # partial match ("phase")
    assert all(s > 0 for _, s in ranked)


def test_no_hints_means_no_deterministic_choice() -> None:
    assert rank(extract_candidates(SNAPSHOT, PAGE), []) == []


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("/detail.html#top", "http://regulator/detail.html"),
        ("HTTP://Regulator:80/a?utm_source=x&id=3", "http://regulator/a?id=3"),
        ("https://regulator:443", "https://regulator/"),
        ("https://regulator:8443/x", "https://regulator:8443/x"),
    ],
)
def test_canonical_url(url: str, expected: str) -> None:
    assert canonical_url(url, PAGE) == expected


def test_document_and_site_detection() -> None:
    assert is_document("http://regulator/docs/A.PDF")
    assert not is_document("http://regulator/detail.html")
    assert same_site("http://regulator/x", PAGE)
    assert not same_site("https://other.example/x", PAGE)


def test_function_words_never_match() -> None:
    link = Candidate(
        CandidateKind.LINK, "Read the full implementation guidance", "e1", "http://x/d"
    )
    assert rank([link], ["Public consultation on the 2 GHz band"]) == []
    assert rank([link], ["New implementation guidance"])  # content words still match
