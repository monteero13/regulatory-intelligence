"""Documents metrics (ADR 0012)."""

from prometheus_client import Counter, Histogram

SCREENINGS = Counter(
    "ri_documents_screenings_total", "Document screenings", ["status", "relevant", "reused"]
)
SCREENING_SECONDS = Histogram(
    "ri_documents_screening_duration_seconds",
    "Screening duration (download to verdict)",
    buckets=(0.5, 1, 5, 10, 30, 60, 120, 300),
)
DOCUMENT_BYTES = Histogram(
    "ri_documents_document_bytes",
    "Downloaded document size",
    buckets=(1e4, 1e5, 1e6, 5e6, 1e7, 2.5e7, 5e7),
)
