from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from ingestion.normalize import change_id_for, is_change, normalize, to_event
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlPage

PAGE = PageCrawlPage(id=1234, name="Energy", url="https://www.example.gov/energy")
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def _check(status: str = "notified", summary: str | None = "Limit lowered") -> PageCrawlCheck:
    return PageCrawlCheck(
        id=98765,
        status=status,
        created_at=datetime(2026, 12, 2, 10, 15, tzinfo=UTC),
        ai_summary=summary,
    )


def test_change_id_is_deterministic_and_account_scoped() -> None:
    assert change_id_for("ana", 1, 2) == change_id_for("ana", 1, 2)
    assert change_id_for("ana", 1, 2) != change_id_for("luis", 1, 2)
    assert change_id_for("ana", 1, 2) != change_id_for("ana", 1, 3)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("initial", False),
        ("notified", True),
        ("ok", True),
        ("learned_noise", True),
        ("skipped", True),
    ],
)
def test_only_baseline_capture_is_not_a_change(status: str, expected: bool) -> None:
    assert is_change(_check(status)) is expected


def test_normalize_maps_documented_fields_without_inventing_data() -> None:
    change = normalize("ana", PAGE, _check(), "-5\n+3", max_diff_chars=100, now=NOW)
    assert change.change_id == change_id_for("ana", 1234, 98765)
    assert str(change.source_url) == "https://www.example.gov/energy"
    assert change.detected_at == datetime(2026, 12, 2, 10, 15, tzinfo=UTC)
    assert change.ingested_at == NOW
    assert change.summary == "Limit lowered"
    assert change.diff == "-5\n+3"
    assert change.diff_truncated is False
    assert change.country is None
    assert change.pagecrawl_status == "notified"


def test_missing_summary_and_diff_stay_none() -> None:
    change = normalize("ana", PAGE, _check(summary=None), None, max_diff_chars=100)
    assert change.summary is None
    assert change.diff is None
    assert change.diff_truncated is False


def test_large_diff_is_truncated_and_flagged() -> None:
    change = normalize("ana", PAGE, _check(), "x" * 150, max_diff_chars=100)
    assert change.diff == "x" * 100
    assert change.diff_truncated is True


def test_event_carries_references_only() -> None:
    change = normalize("ana", PAGE, _check(), "-5\n+3", max_diff_chars=100)
    event = to_event(change)
    assert event.event_type == "change.normalized"
    assert event.event_version == 1
    assert event.account_id == "ana"
    assert event.correlation_id == str(change.change_id)
    assert event.payload.change_id == change.change_id
    assert "diff" not in event.payload.model_dump()


def test_invalid_page_url_is_rejected() -> None:
    page = PageCrawlPage(id=1, url="not-a-url")
    with pytest.raises(ValidationError):
        normalize("ana", page, _check(), None, max_diff_chars=100)
