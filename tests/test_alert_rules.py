"""Alert rules must only reference metrics that the services actually define (no drift).

Rule logic itself is unit-tested with promtool:
    docker run --rm -v "$PWD/infrastructure/prometheus":/rules -w /rules \
        --entrypoint promtool prom/prometheus:v3.15.1 test rules alerts_test.yml
"""

import re
from pathlib import Path

import yaml
from prometheus_client import REGISTRY

import browser.metrics  # noqa: F401  (register metrics)
import common.metrics  # noqa: F401
import documents.metrics  # noqa: F401
import ingestion.metrics  # noqa: F401
import orchestrator.metrics  # noqa: F401

RULES = Path(__file__).parents[1] / "infrastructure" / "prometheus" / "alerts.yml"


def _defined_samples() -> set[str]:
    names: set[str] = set()
    for collector in REGISTRY.collect():
        names.add(collector.name)
        names.update(sample.name for sample in collector.samples)
        names.update(
            f"{collector.name}{suffix}" for suffix in ("_total", "_count", "_sum", "_bucket")
        )
    return names


def test_alert_rules_reference_defined_metrics() -> None:
    rules = yaml.safe_load(RULES.read_text())
    expressions = [r["expr"] for g in rules["groups"] for r in g["rules"]]
    used = {m for expr in expressions for m in re.findall(r"\b(ri_[a-z_]+)", expr)}
    assert used, "expected application metrics in alert rules"
    assert used <= _defined_samples(), f"undefined metrics: {sorted(used - _defined_samples())}"


def test_every_alert_has_severity_and_summary() -> None:
    rules = yaml.safe_load(RULES.read_text())
    for group in rules["groups"]:
        for rule in group["rules"]:
            assert rule["labels"]["severity"] in {"warning", "critical"}, rule["alert"]
            assert rule["annotations"]["summary"], rule["alert"]
