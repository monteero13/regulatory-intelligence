"""Parsing of real Playwright MCP v0.0.86 responses (captured from the fixture site)."""

import pytest

from browser.playwright import (
    PlaywrightError,
    parse_evaluate_result,
    parse_page_info,
    parse_snapshot,
)

NAVIGATE_OK = """### Ran Playwright code
```js
await page.goto('http://regulator/index.html');
```
### Page
- Page URL: http://regulator/index.html
- Page Title: Example Regulator — Emissions
- Console: 1 errors, 0 warnings
### Snapshot
- [Snapshot](.playwright-mcp/page-2026-12-02T17-42-28-627Z.yml)"""

NAVIGATE_404 = """### Page
- Page URL: http://regulator/missing-page.html
- Page Title: 404 Not Found
- HTTP status: 404 Not Found
- Console: 1 errors, 0 warnings"""

SNAPSHOT = """### Page
- Page URL: http://regulator/index.html
### Snapshot
```yaml
- generic [active] [ref=e1]:
  - button "View amendment details" [ref=e6]
```
"""

EVALUATE = """### Result
{
  "text": "Amendment 2026/14 details",
  "links": [{"text": "PDF", "href": "http://regulator/docs/a.pdf"}]
}
### Ran Playwright code
```js
await page.evaluate('() => 1');
```"""


def test_page_info_ok() -> None:
    info = parse_page_info(NAVIGATE_OK)
    assert info.url == "http://regulator/index.html"
    assert info.title == "Example Regulator — Emissions"
    assert info.http_status is None


def test_page_info_http_error_is_detected() -> None:
    assert parse_page_info(NAVIGATE_404).http_status == 404


def test_snapshot_yaml_extracted() -> None:
    assert 'button "View amendment details" [ref=e6]' in parse_snapshot(SNAPSHOT)


def test_evaluate_json_result() -> None:
    result = parse_evaluate_result(EVALUATE)
    assert result["links"][0]["href"] == "http://regulator/docs/a.pdf"


def test_evaluate_string_result() -> None:
    assert parse_evaluate_result('### Result\n"Phase 1"\n### Ran Playwright code') == "Phase 1"


@pytest.mark.parametrize(
    ("parser", "text"),
    [(parse_snapshot, "### Page\nno yaml"), (parse_evaluate_result, "### Error\nboom")],
)
def test_unexpected_shapes_raise(parser: object, text: str) -> None:
    with pytest.raises(PlaywrightError):
        parser(text)  # type: ignore[operator]
