# Architecture overview

## Services

| Service | Responsibility | Talks to | Must not |
|---|---|---|---|
| ingestion | PageCrawl polling, normalization, persistence of detected changes, event publishing | MongoDB, RabbitMQ, PageCrawl | classify changes |
| orchestrator | LangGraph workflow, noise filtering, classification, routing, aggregation; MongoDB MCP knowledge adapter | MongoDB, PostgreSQL, RabbitMQ, browser (HTTP), documents (HTTP), LLM | automate browsers |
| browser | Playwright MCP investigation (modal, diagram, dedicated page), screenshots, document discovery (ADR 0009) | Playwright MCP sidecar, artifact storage, LLM (optional fallback) | extract documents |
| documents | PDF download (SSRF-guarded), validation, PyMuPDF extraction, LLM screening (ADR 0010) | MongoDB, artifact storage, LLM | poll PageCrawl |

Services never import each other; shared code lives in `packages/contracts` (stable contracts) and `packages/common` (settings, logging, health app, readiness checks).

## MVP flow

```text
PageCrawl ──poll──> ingestion ──persist──> MongoDB (changes)
                        │ change.normalized (RabbitMQ)
                        ▼
                   orchestrator (LangGraph, checkpoints in PostgreSQL, ADR 0008)
                        │  filter noise → knowledge (MongoDB MCP) → classify (LLM)
                        ├── HTTP /v1 ──> browser    (ambiguous changes)
                        ├── HTTP /v1 ──> documents  (discovered PDFs)
                        ▼
                   MongoDB (assessments, executions) + workflow.completed / workflow.failed
```

Communication choices: [ADR 0002](../decisions/0002-service-communication.md). Events: [contracts/events.md](../contracts/events.md).

## Data ownership

- **MongoDB `ri_business`**: business entities and results (ingestion: `pagecrawl_accounts`, `changes`, `outbox`; orchestrator: `assessments`, `executions`; browser: `investigations`; documents: `documents`, `screenings`, `document_changes`). Each collection has one writer service ([ADR 0003](../decisions/0003-mongodb-ownership.md)). Single-node replica set `rs0` in dev for transactions.
- **Regulatory knowledge**: separate database, read only through the MongoDB MCP adapter in the orchestrator. Collections are documented when the real MCP server is inspected (Phase 2).
- **PostgreSQL**: LangGraph checkpoints only. Not a business source of truth.
- **Artifact storage**: screenshots, PDFs and extracted content. Docker volume `artifacts-data` mounted at `/data/artifacts` in browser and documents; only references travel in messages, HTTP responses and graph state.

## PDF MCP server

`pdf-mcp` (same image as documents) exposes the `regulatory-pdf` MCP server at `http://localhost:8005/mcp`: open a PDF by URL and query it in bounded pieces (info, outline, search, page text, page image). The documents service uses it through a bounded agent when the fast screening path cannot decide; Claude Code can use it via `.mcp.json`. See [ADR 0013](../decisions/0013-pdf-mcp-and-screening-agent.md).

## Monitoring dashboard

`dashboard` (Streamlit, read-only) at `http://localhost:8501` aggregates MongoDB, the trace API, Prometheus, RabbitMQ and service readiness. See [ADR 0014](../decisions/0014-monitoring-dashboard.md).

## Traceability

`correlation_id` = `change_id` and `execution_id` = UUIDv5(`change_id`) across every service. `GET /v1/traces/{change_id}` on the orchestrator returns the change, events, execution attempts, assessment, investigations (with MCP call metadata and tool versions) and screened documents. See [ADR 0011](../decisions/0011-traceability.md).

## Observability

Every service exposes `GET /metrics` (Prometheus); RabbitMQ queue depth comes from its built-in plugin; alert rules live in `infrastructure/prometheus/alerts.yml`. See [ADR 0012](../decisions/0012-observability.md).

## Operational conventions

- Configuration from environment variables, validated at startup (`common.settings.BaseServiceSettings`).
- JSON logs on stdout with `service`, `correlation_id` and, when bound, `execution_id`, `change_id`, `account_id` (`common.log.trace_context`).
- `X-Correlation-ID` header is accepted or generated and returned on every HTTP response.
- `GET /health`: liveness, no dependencies. `GET /ready`: 200 only when every dependency check passes, else 503 with per-check `ok`/`fail` (details only in logs).

## Open decisions

- Origin of accounts, analysts and monitored URLs (PageCrawl, our MongoDB or both) — Phase 1.
- PageCrawl API capabilities (endpoints, pagination, rate limits, webhooks) — need documentation before Phase 1.
- Concrete MongoDB MCP server, transport and knowledge collections — Phase 2.
- Playwright MCP deployment (sidecar of browser?) — Phase 4.
