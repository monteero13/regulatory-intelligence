# orchestrator

LangGraph regulatory workflow (Phase 3) and relevance classification with the MongoDB MCP knowledge adapter (Phase 2). Calls `browser` and `documents` over versioned HTTP (ADR 0002). Must not implement browser automation.

Status: Phase 3 workflow implemented ([ADR 0008](../../docs/decisions/0008-langgraph-workflow.md)): LangGraph graph with PostgreSQL checkpoints, `change.normalized` consumer, `assessments` persistence. Classification per [ADR 0007](../../docs/decisions/0007-relevance-classification.md). Investigations call the browser service over HTTP (`browser_client.py`, [ADR 0009](../../docs/decisions/0009-browser-investigation.md)). Documents are screened by the documents service ([ADR 0010](../../docs/decisions/0010-document-screening.md)). Pending: knowledge MCP adapter (static example knowledge meanwhile).

| Module | Responsibility |
|---|---|
| `domain.py` | classification result, evidence, regulatory context models |
| `noise.py` | deterministic `TECHNICAL_NOISE` filter (`noise_filter/v1`) |
| `classifier.py` | LLM classification with evidence verification; failures → `ERROR` |
| `prompts/classify_relevance.py` | versioned prompt (`classify_relevance/v1`) |
| `llm.py` | provider-agnostic chat model (`init_chat_model`) |
| `state.py` | typed workflow state (references only), `execution_id` |
| `nodes.py` | one function per graph node + final decision (`decide`) |
| `graph.py` | graph, conditional routing, retry/timeout policies |
| `runner.py` | start / resume / skip duplicate executions |
| `consumer.py` | RabbitMQ topology, `change.normalized` consumer, bounded retries |
| `repository.py` | read `changes`; write `assessments` and `executions` (attempt history) |
| `trace.py` | read-only end-to-end trace across collections (`GET /v1/traces/{change_id}`) |
| `knowledge.py` | static knowledge provider (dev/e2e) |
| `ports.py` | node dependencies; unavailable stand-ins when a service is not configured |
| `clients.py` | HTTP clients for `POST /v1/investigations` and `POST /v1/screenings` |

## Configuration

| Variable | Required | Description |
|---|---|---|
| `ENVIRONMENT` | yes | `dev` \| `test` \| `prod` |
| `LOG_LEVEL` | no | default `INFO` |
| `MONGODB_URI` | yes | business database (`ri_business`) |
| `POSTGRES_DSN` | yes | LangGraph checkpoints |
| `RABBITMQ_URL` | yes | event broker |
| `LLM_PROVIDER` / `LLM_MODEL` | for classification | `azure_openai` (langchain-openai installed); other providers need their LangChain package |
| `LLM_BASE_URL` / `LLM_API_KEY` | provider-dependent | Azure: resource endpoint `https://<resource>.openai.azure.com/` |
| `LLM_API_VERSION` / `LLM_DEPLOYMENT` | Azure: version required | deployment defaults to `LLM_MODEL` |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_ATTEMPTS` / `LLM_MAX_DIFF_CHARS` | no | 60 / 2 / 12000 |
| `KNOWLEDGE_MCP_URL` / `KNOWLEDGE_MCP_TOKEN` | for knowledge access | private HTTP MCP server; token optional |
| `KNOWLEDGE_DATABASE` | for knowledge access | knowledge database name |
| `WORKFLOW_CONSUMER_ENABLED` | no | `false`: topology declared, events wait in the queue |
| `KNOWLEDGE_PROVIDER` / `KNOWLEDGE_STATIC_PATH` | when consumer enabled | `static` + JSON file (`mcp` pending) |
| `MESSAGE_MAX_ATTEMPTS` / `MESSAGE_RETRY_DELAY_SECONDS` | no | 3 / 10 — consumer-level retries before DLQ |
| `NODE_TIMEOUT_SECONDS` / `NODE_MAX_ATTEMPTS` | no | 120 / 3 — per-node timeout and in-graph retries |
| `CONSUMER_PREFETCH` / `DELIVERY_LIMIT` | no | 1 / 5 |
| `BROWSER_URL` / `BROWSER_TIMEOUT_SECONDS` | no | unset / 240 — unset: investigations end in `PENDING_REVIEW` |
| `DOCUMENTS_URL` / `DOCUMENTS_TIMEOUT_SECONDS` | no | unset / 180 — unset: screenings unavailable → `PENDING_REVIEW` |

## Inspecting the knowledge MCP server

```bash
uv run --env-file .env python scripts/inspect_mcp.py > docs/contracts/knowledge-mcp-tools.json
```

Read-only (`initialize` + `list_tools`). The output documents the server's real tools and schemas before the adapter is written.

## Endpoints

- `GET /health` — liveness.
- `GET /metrics` — Prometheus metrics (ADR 0012).
- `GET /ready` — MongoDB, PostgreSQL and RabbitMQ reachable.
- `GET /v1/traces/{change_id}` — everything recorded for a change across services ([ADR 0011](../../docs/decisions/0011-traceability.md)); internal diagnostics only.

## Commands

```bash
uv run pytest services/orchestrator
uv run --env-file .env pytest -m llm_live tests/integration -v   # one real LLM call
uv run --package orchestrator uvicorn orchestrator.main:build_app --factory --reload   # needs env vars
docker build -f services/orchestrator/Dockerfile -t ri-orchestrator .
docker compose up orchestrator
```
