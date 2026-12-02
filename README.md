# Regulatory Intelligence Platform

Monitors regulatory websites, classifies detected changes, investigates ambiguous ones and screens associated documents. See [CLAUDE.md](CLAUDE.md) for engineering rules, [ROADMAP.md](ROADMAP.md) for phases, [docs/architecture/overview.md](docs/architecture/overview.md) for the architecture and [docs/decisions/](docs/decisions/) for ADRs.

**Status:** Phase 8 — ingestion (PageCrawl → `change.normalized`), orchestrator workflow (LangGraph + PostgreSQL checkpoints → `assessments`), browser investigation (Playwright MCP) and document screening (PyMuPDF + LLM), with end-to-end traceability (`GET /v1/traces/{change_id}`, ADR 0011) and observability (Prometheus metrics and alerts, ADR 0012). Phase 7 (Docling) is deferred until the MVP is validated. PyMuPDF is used under AGPL-3.0 (ADR 0010).

## Layout

```text
services/{ingestion,orchestrator,browser,documents}   independently deployable services
packages/contracts                                    shared Pydantic contracts (event envelope, enums)
packages/common                                       settings, JSON logging, health/readiness app
tests/integration                                     tests against the Compose environment
docs/                                                 architecture, ADRs, contracts
```

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.13 is installed by uv if missing)
- Docker with Compose v2

## Setup

```bash
uv sync --all-packages
cp .env.example .env          # adjust passwords; set POSTGRES_HOST_PORT if 5432 is taken
docker compose up -d --build --wait
docker compose --profile test up -d   # adds the fixture regulatory site for integration tests
# If fixture pages return 404 after switching git branches, the bind mount went stale:
# docker compose --profile test up -d --force-recreate fixture-site
```

| Service | URL |
|---|---|
| ingestion | http://localhost:8001/health, `/ready` |
| orchestrator | http://localhost:8002/health, `/ready`, `GET /v1/traces/{change_id}` |
| browser | http://localhost:8003/health, `/ready`, `POST /v1/investigations` |
| Playwright MCP | http://localhost:8931/mcp (sidecar) |
| documents | http://localhost:8004/health, `/ready`, `POST /v1/screenings` |
| RabbitMQ management | http://localhost:15672 |
| **Monitoring dashboard** | **http://localhost:8501** (Streamlit, read-only, ADR 0014) |
| Prometheus (metrics, alerts) | http://localhost:9090 |
| regulatory-pdf MCP server | http://localhost:8005/mcp (registered in `.mcp.json` for Claude Code, ADR 0013) |
| Service metrics | `GET /metrics` on every service |

## Commands

Full step-by-step test guide (automated checks, live Azure/PageCrawl, acceptance scenarios): [docs/testing.md](docs/testing.md).

```bash
uv run pytest                                                   # unit tests (no Docker, no LLM)
uv run --env-file .env pytest -m integration tests/integration -v   # needs docker compose up
uv run --env-file .env pytest -m pagecrawl_live tests/integration -v  # real PageCrawl API
uv run ruff check . && uv run ruff format --check .
uv run mypy
docker run --rm -v "$PWD/infrastructure/prometheus":/rules -w /rules --entrypoint promtool prom/prometheus:v3.15.1 test rules alerts_test.yml   # alert rule tests
docker build -f services/<service>/Dockerfile -t ri-<service> .  # build one service
docker compose logs -f <service>
docker compose down                                             # add -v to drop volumes
```

Unit test file names must be unique across the repository (e.g. `test_<service>_health.py`) because mypy and pytest see all test modules together.

Each service documents its own configuration in `services/<service>/README.md`.
