"""Ingestion metrics (ADR 0012)."""

from prometheus_client import Counter, Gauge, Histogram

CHANGES_STORED = Counter(
    "ri_ingestion_changes_stored_total", "New changes stored from PageCrawl", ["account"]
)
POLL_FAILURES = Counter(
    "ri_ingestion_poll_failures_total",
    "Polling failures",
    ["scope"],  # cycle | account | page
)
PAGECRAWL_REQUESTS = Counter(
    "ri_ingestion_pagecrawl_requests_total", "PageCrawl API requests", ["operation", "status"]
)
PAGECRAWL_SECONDS = Histogram(
    "ri_ingestion_pagecrawl_request_duration_seconds", "PageCrawl API latency", ["operation"]
)
EVENTS_PUBLISHED = Counter(
    "ri_ingestion_events_published_total", "Outbox events confirmed by RabbitMQ", ["event_type"]
)
OUTBOX_PENDING = Gauge("ri_ingestion_outbox_pending", "Outbox events not yet published")
