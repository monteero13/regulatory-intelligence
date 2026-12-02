"""Prometheus metrics shared by every service (ADR 0012).

Names are prefixed `ri_`; the Prometheus `job` label identifies the service. Labels must stay
low-cardinality: route templates, statuses, tools, models, accounts (a handful of analysts).
"""

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "ri_http_requests_total", "HTTP requests served", ["method", "route", "status"]
)
HTTP_SECONDS = Histogram(
    "ri_http_request_duration_seconds", "HTTP request latency", ["method", "route"]
)

LLM_CALLS = Counter("ri_llm_calls_total", "LLM calls", ["model", "outcome"])
LLM_SECONDS = Histogram(
    "ri_llm_call_duration_seconds",
    "LLM call latency",
    ["model"],
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
LLM_TOKENS = Counter("ri_llm_tokens_total", "LLM tokens", ["model", "kind"])
LLM_COST = Counter(
    "ri_llm_cost_total", "Estimated LLM cost (configured prices, currency units)", ["model"]
)
