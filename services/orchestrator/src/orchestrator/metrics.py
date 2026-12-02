"""Orchestrator metrics (ADR 0012)."""

from prometheus_client import Counter, Histogram

WORKFLOW_RUNS = Counter(
    "ri_orchestrator_workflow_runs_total",
    "Processed change events",
    ["outcome"],  # COMPLETED | RESUMED | DUPLICATE | FAILED | UNREADABLE
)
WORKFLOW_SECONDS = Histogram(
    "ri_orchestrator_workflow_duration_seconds",
    "Workflow run duration",
    buckets=(0.5, 1, 5, 15, 30, 60, 120, 300, 600),
)
ASSESSMENTS = Counter(
    "ri_orchestrator_assessments_total", "Persisted assessments by final status", ["status"]
)
NODE_ERRORS = Counter(
    "ri_orchestrator_node_errors_total", "Errors recorded by workflow nodes", ["node", "kind"]
)
