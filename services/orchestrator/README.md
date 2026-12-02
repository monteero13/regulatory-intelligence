# orchestrator

LangGraph regulatory workflow (Phase 3) and relevance classification with the MongoDB MCP knowledge adapter (Phase 2). Calls `browser` and `documents` over versioned HTTP (ADR 0002). Must not implement browser automation.

Phase 2 status: deterministic noise filter and LLM classifier implemented and tested in isolation ([ADR 0007](../../docs/decisions/0007-relevance-classification.md)). Knowledge MCP adapter pending: the real server's tools must be inspected first. Not yet wired into a graph (Phase 3).

| Module | Responsibility |
|---|---|
| `domain.py` | classification result, evidence, regulatory context models |
| `noise.py` | deterministic `TECHNICAL_NOISE` filter (`noise_filter/v1`) |
| `classifier.py` | LLM classification with evidence verification; failures → `ERROR` |
| `prompts/classify_relevance.py` | versioned prompt (`classify_relevance/v1`) |
| `llm.py` | provider-agnostic chat model (`init_chat_model`) |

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

## Inspecting the knowledge MCP server

```bash
uv run --env-file .env python scripts/inspect_mcp.py > docs/contracts/knowledge-mcp-tools.json
```

Read-only (`initialize` + `list_tools`). The output documents the server's real tools and schemas before the adapter is written.

## Endpoints

- `GET /health` — liveness.
- `GET /ready` — MongoDB, PostgreSQL and RabbitMQ reachable.

## Commands

```bash
uv run pytest services/orchestrator
uv run --env-file .env pytest -m llm_live tests/integration -v   # one real LLM call
uv run --package orchestrator uvicorn orchestrator.main:build_app --factory --reload   # needs env vars
docker build -f services/orchestrator/Dockerfile -t ri-orchestrator .
docker compose up orchestrator
```
