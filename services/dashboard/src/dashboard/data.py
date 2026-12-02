"""Read-only data access for the monitoring UI (ADR 0014).

Sources: MongoDB (business collections), orchestrator trace API, Prometheus HTTP API,
RabbitMQ management API, each service's /ready and the artifact volume (screenshots).
Nothing here writes. Failures are returned as values so one source never breaks the page.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pymongo import DESCENDING, MongoClient

from common.storage import ArtifactStore
from dashboard.settings import DashboardSettings

STATUSES = ("RELEVANT", "NOT_RELEVANT", "AMBIGUOUS", "TECHNICAL_NOISE", "PENDING_REVIEW", "ERROR")


@dataclass(frozen=True)
class Unavailable:
    source: str
    error: str


class Sources:
    def __init__(
        self,
        settings: DashboardSettings,
        mongo: MongoClient[dict[str, Any]],
        http: httpx.Client,
    ) -> None:
        self._settings = settings
        self._db = mongo[settings.mongodb_database]
        self._http = http
        self._artifacts = ArtifactStore(settings.artifacts_dir)

    # --- service health -------------------------------------------------------------------
    def services_health(self) -> list[dict[str, Any]]:
        targets = dict(self._settings.services)
        rows = []
        for name, url in targets.items():
            rows.append(self._probe(name, f"{url}/ready"))
        rows.append(self._probe("pdf-mcp", f"{self._settings.pdf_mcp_url}/health"))
        rows.append(self._probe("prometheus", f"{self._settings.prometheus_url}/-/ready"))
        rows.append(
            self._probe(
                "rabbitmq", f"{self._settings.rabbitmq_management_url}/api/overview", auth=True
            )
        )
        return rows

    def _probe(self, name: str, url: str, auth: bool = False) -> dict[str, Any]:
        try:
            response = self._http.get(url, timeout=5, auth=self._rabbit_auth() if auth else None)
        except httpx.HTTPError as exc:
            return {
                "service": name,
                "ok": False,
                "status": "unreachable",
                "detail": type(exc).__name__,
            }
        detail = ""
        if response.headers.get("content-type", "").startswith("application/json"):
            checks = response.json().get("checks") if isinstance(response.json(), dict) else None
            if checks:
                detail = ", ".join(f"{k}={v}" for k, v in checks.items())
        return {
            "service": name,
            "ok": response.status_code == 200,
            "status": str(response.status_code),
            "detail": detail,
        }

    # --- RabbitMQ -----------------------------------------------------------------------
    def _rabbit_auth(self) -> tuple[str, str]:
        return (self._settings.rabbitmq_user, self._settings.rabbitmq_password.get_secret_value())

    def queues(self) -> list[dict[str, Any]] | Unavailable:
        try:
            response = self._http.get(
                f"{self._settings.rabbitmq_management_url}/api/queues",
                auth=self._rabbit_auth(),
                timeout=5,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return Unavailable("rabbitmq", str(exc))
        return [
            {
                "queue": q["name"],
                "ready": q.get("messages_ready", 0),
                "unacked": q.get("messages_unacknowledged", 0),
                "consumers": q.get("consumers", 0),
                "type": q.get("type", ""),
                "dead_letter": q["name"].endswith(".dlq"),
            }
            for q in response.json()
        ]

    # --- Prometheus ---------------------------------------------------------------------
    def alerts(self) -> list[dict[str, Any]] | Unavailable:
        try:
            response = self._http.get(f"{self._settings.prometheus_url}/api/v1/rules", timeout=5)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return Unavailable("prometheus", str(exc))
        rows = []
        for group in response.json()["data"]["groups"]:
            for rule in group["rules"]:
                if rule.get("type") != "alerting":
                    continue
                rows.append(
                    {
                        "alert": rule["name"],
                        "state": rule.get("state", "inactive"),
                        "severity": rule.get("labels", {}).get("severity", ""),
                        "active": len(rule.get("alerts", [])),
                        "summary": rule.get("annotations", {}).get("summary", ""),
                    }
                )
        return rows

    def prom_query(self, query: str) -> list[dict[str, Any]] | Unavailable:
        try:
            response = self._http.get(
                f"{self._settings.prometheus_url}/api/v1/query", params={"query": query}, timeout=10
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return Unavailable("prometheus", str(exc))
        return [
            {**r["metric"], "value": float(r["value"][1])}
            for r in response.json()["data"]["result"]
        ]

    def prom_range(self, query: str, minutes: int = 60) -> list[dict[str, Any]] | Unavailable:
        end = datetime.now(UTC)
        step = max(minutes * 60 // 120, 15)
        try:
            response = self._http.get(
                f"{self._settings.prometheus_url}/api/v1/query_range",
                params={
                    "query": query,
                    "start": (end - timedelta(minutes=minutes)).timestamp(),
                    "end": end.timestamp(),
                    "step": step,
                },
                timeout=10,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return Unavailable("prometheus", str(exc))
        rows = []
        for series in response.json()["data"]["result"]:
            label = (
                ",".join(
                    f"{k}={v}"
                    for k, v in sorted(series["metric"].items())
                    if k not in ("instance", "__name__")
                )
                or "value"
            )
            for timestamp, value in series["values"]:
                rows.append(
                    {
                        "time": datetime.fromtimestamp(float(timestamp), UTC),
                        "series": label,
                        "value": float(value),
                    }
                )
        return rows

    # --- MongoDB: business data --------------------------------------------------------
    def counts(self) -> dict[str, int]:
        db = self._db
        return {
            "changes": db["changes"].estimated_document_count(),
            "assessments": db["assessments"].estimated_document_count(),
            "pending_review": db["assessments"].count_documents(
                {"final_result.status": "PENDING_REVIEW"}
            ),
            "errors": db["assessments"].count_documents({"final_result.status": "ERROR"}),
            "outbox_pending": db["outbox"].count_documents({"published_at": None}),
            "investigations": db["investigations"].estimated_document_count(),
            "documents": db["documents"].estimated_document_count(),
            "accounts": db["pagecrawl_accounts"].count_documents({"enabled": True}),
        }

    def assessment_status_counts(self) -> dict[str, int]:
        pipeline = [{"$group": {"_id": "$final_result.status", "n": {"$sum": 1}}}]
        found = {row["_id"]: row["n"] for row in self._db["assessments"].aggregate(pipeline)}
        return {status: found.get(status, 0) for status in STATUSES if found.get(status)} | {
            k: v for k, v in found.items() if k not in STATUSES and k
        }

    def assessments(
        self, limit: int = 200, status: str | None = None, account: str | None = None
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        if status:
            query["final_result.status"] = status
        if account:
            query["account_id"] = account
        rows = []
        for doc in self._db["assessments"].find(query).sort("updated_at", DESCENDING).limit(limit):
            final = doc.get("final_result") or {}
            classification = final.get("classification") or {}
            investigation = final.get("investigation") or {}
            rows.append(
                {
                    "updated_at": doc.get("updated_at"),
                    "status": final.get("status"),
                    "reason": final.get("reason"),
                    "classification": classification.get("status"),
                    "confidence": classification.get("confidence"),
                    "investigation": investigation.get("status"),
                    "documents": len(final.get("document_results") or []),
                    "account": doc.get("account_id"),
                    "url": doc.get("source_url"),
                    "change_id": doc.get("change_id"),
                    "model": doc.get("classifier"),
                    "errors": len(doc.get("errors") or []),
                }
            )
        return rows

    def changes(self, limit: int = 200, account: str | None = None) -> list[dict[str, Any]]:
        query = {"account_id": account} if account else {}
        projection = {"diff": 0}
        rows = []
        for doc in (
            self._db["changes"].find(query, projection).sort("ingested_at", DESCENDING).limit(limit)
        ):
            rows.append(
                {
                    "detected_at": doc.get("detected_at"),
                    "ingested_at": doc.get("ingested_at"),
                    "account": doc.get("account_id"),
                    "page": doc.get("page_name"),
                    "url": doc.get("source_url"),
                    "pagecrawl_status": doc.get("pagecrawl_status"),
                    "priority": (doc.get("pagecrawl_details") or {}).get("priority_score"),
                    "visual_diff_%": (doc.get("pagecrawl_details") or {}).get("visual_diff"),
                    "summary": (doc.get("summary") or "")[:200],
                    "diff_truncated": doc.get("diff_truncated"),
                    "change_id": doc["_id"],
                }
            )
        return rows

    def change_diff(self, change_id: str) -> str | None:
        doc = self._db["changes"].find_one({"_id": change_id}, {"diff": 1})
        return doc.get("diff") if doc else None

    def accounts(self) -> list[dict[str, Any]]:
        """Never returns tokens."""
        return [
            {
                "account": d["_id"],
                "enabled": d.get("enabled"),
                "workspace_id": d.get("workspace_id"),
                "updated_at": d.get("updated_at"),
            }
            for d in self._db["pagecrawl_accounts"].find({}, {"token_encrypted": 0})
        ]

    def executions(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = []
        for doc in self._db["executions"].find().sort("last_attempt_at", DESCENDING).limit(limit):
            attempts = doc.get("attempts") or []
            rows.append(
                {
                    "last_attempt_at": doc.get("last_attempt_at"),
                    "last_outcome": doc.get("last_outcome"),
                    "attempts": doc.get("attempt_count", len(attempts)),
                    "last_duration_ms": attempts[-1].get("duration_ms") if attempts else None,
                    "last_error": doc.get("last_error"),
                    "account": doc.get("account_id"),
                    "change_id": doc.get("change_id"),
                }
            )
        return rows

    def investigations(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = []
        projection = {"request.hints": 0, "response.extracted.excerpt": 0}
        for doc in (
            self._db["investigations"]
            .find({}, projection)
            .sort("created_at", DESCENDING)
            .limit(limit)
        ):
            response = doc.get("response") or {}
            tooling = response.get("tooling") or {}
            calls = doc.get("mcp_calls") or []
            rows.append(
                {
                    "created_at": doc.get("created_at"),
                    "status": response.get("status"),
                    "selection": response.get("selection"),
                    "screenshots": len(response.get("screenshots") or []),
                    "extracted": len(response.get("extracted") or []),
                    "documents": len(response.get("document_refs") or []),
                    "mcp_calls": len(calls),
                    "mcp_errors": sum(1 for c in calls if not c.get("ok")),
                    "mcp_server": tooling.get("mcp_server"),
                    "error": response.get("error"),
                    "url": (doc.get("request") or {}).get("source_url"),
                    "change_id": doc.get("change_id"),
                }
            )
        return rows

    def screenings(self, limit: int = 200) -> list[dict[str, Any]]:
        links = list(
            self._db["document_changes"].find().sort("updated_at", DESCENDING).limit(limit)
        )
        ids = [link["screening_id"] for link in links if link.get("screening_id")]
        results = {
            s["_id"]: s["result"] for s in self._db["screenings"].find({"_id": {"$in": ids}})
        }
        rows = []
        for link in links:
            result = results.get(link.get("screening_id")) or {}
            rows.append(
                {
                    "updated_at": link.get("updated_at"),
                    "document": link.get("document_url"),
                    "relevant": result.get("relevant"),
                    "method": result.get("method"),
                    "findings": len(result.get("findings") or []),
                    "pages_screened": result.get("pages_screened"),
                    "screened": bool(result),
                    "sha256": link.get("document_sha256"),
                    "change_id": link.get("change_id"),
                }
            )
        return rows

    def llm_interactions(
        self, limit: int = 200, purpose: str | None = None
    ) -> list[dict[str, Any]]:
        query = {"purpose": purpose} if purpose else {}
        rows = []
        for doc in (
            self._db["llm_interactions"]
            .find(query, {"messages": 0})
            .sort("created_at", DESCENDING)
            .limit(limit)
        ):
            usage = doc.get("usage") or {}
            response = doc.get("response") or {}
            answer = response.get("tool_calls") or response.get("content") or doc.get("error") or ""
            rows.append(
                {
                    "created_at": doc.get("created_at"),
                    "service": doc.get("service"),
                    "purpose": doc.get("purpose"),
                    "outcome": doc.get("outcome"),
                    "duration_ms": doc.get("duration_ms"),
                    "tokens_in": usage.get("input_tokens"),
                    "tokens_out": usage.get("output_tokens"),
                    "model": doc.get("model"),
                    "answer": str(answer)[:160],
                    "change_id": doc.get("change_id"),
                }
            )
        return rows

    # --- Trace and artifacts ------------------------------------------------------------
    def trace(self, change_id: str) -> dict[str, Any] | Unavailable | None:
        try:
            response = self._http.get(
                f"{self._settings.orchestrator_url}/v1/traces/{change_id}", timeout=15
            )
        except httpx.HTTPError as exc:
            return Unavailable("orchestrator", str(exc))
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            return Unavailable("orchestrator", f"HTTP {response.status_code}")
        data: dict[str, Any] = response.json()
        return data

    def artifact(self, ref: str) -> bytes | None:
        try:
            return self._artifacts.get(ref)
        except (ValueError, OSError):
            return None
