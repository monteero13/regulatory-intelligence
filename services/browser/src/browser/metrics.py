"""Browser metrics (ADR 0012)."""

from prometheus_client import Counter, Histogram

INVESTIGATIONS = Counter(
    "ri_browser_investigations_total", "Investigations", ["status", "selection"]
)
INVESTIGATION_SECONDS = Histogram(
    "ri_browser_investigation_duration_seconds",
    "Investigation duration",
    buckets=(1, 5, 10, 20, 30, 60, 120, 180, 300),
)
MCP_CALLS = Counter("ri_browser_mcp_calls_total", "Playwright MCP tool calls", ["tool", "ok"])
MCP_SECONDS = Histogram(
    "ri_browser_mcp_call_duration_seconds", "Playwright MCP tool call latency", ["tool"]
)
