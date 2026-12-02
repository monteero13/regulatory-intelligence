# Regulatory Intelligence Platform

Monitors regulatory websites, classifies detected changes, investigates ambiguous ones and screens associated documents. See [CLAUDE.md](CLAUDE.md) for engineering rules, [ROADMAP.md](ROADMAP.md) for phases, [docs/architecture/overview.md](docs/architecture/overview.md) for the architecture and [docs/decisions/](docs/decisions/) for ADRs.

**Status:** Phase 4 — ingestion (PageCrawl → `change.normalized`), orchestrator workflow (LangGraph + PostgreSQL checkpoints → `assessments`) and browser investigation (Playwright MCP sidecar). Documents is a Phase 0 skeleton.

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
```

| Service | URL |
|---|---|
| ingestion | http://localhost:8001/health, `/ready` |
| orchestrator | http://localhost:8002/health, `/ready` |
| browser | http://localhost:8003/health, `/ready`, `POST /v1/investigations` |
| Playwright MCP | http://localhost:8931/mcp (sidecar) |
| documents | http://localhost:8004/health, `/ready` |
| RabbitMQ management | http://localhost:15672 |

## Commands

```bash
uv run pytest                                                   # unit tests (no Docker, no LLM)
uv run --env-file .env pytest -m integration tests/integration -v   # needs docker compose up
uv run --env-file .env pytest -m pagecrawl_live tests/integration -v  # real PageCrawl API
uv run ruff check . && uv run ruff format --check .
uv run mypy
docker build -f services/<service>/Dockerfile -t ri-<service> .  # build one service
docker compose logs -f <service>
docker compose down                                             # add -v to drop volumes
```

Unit test file names must be unique across the repository (e.g. `test_<service>_health.py`) because mypy and pytest see all test modules together.

Each service documents its own configuration in `services/<service>/README.md`.
