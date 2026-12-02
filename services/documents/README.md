# documents

PDF retrieval, validation and PyMuPDF screening (Phase 5). Docling is post-MVP and requires explicit approval. Must not implement PageCrawl polling or browser automation.

Phase 0 status: health/readiness skeleton only. Called by the orchestrator over versioned HTTP (ADR 0002).

## Configuration

| Variable | Required | Description |
|---|---|---|
| `ENVIRONMENT` | yes | `dev` \| `test` \| `prod` |
| `LOG_LEVEL` | no | default `INFO` |
| `MONGODB_URI` | yes | business database (`ri_business`) |
| `ARTIFACTS_DIR` | yes | writable artifact storage (Docker volume in dev) |

## Endpoints

- `GET /health` — liveness.
- `GET /ready` — MongoDB reachable and artifact directory writable.

## Commands

```bash
uv run pytest services/documents
uv run --package documents uvicorn documents.main:build_app --factory --reload   # needs env vars
docker build -f services/documents/Dockerfile -t ri-documents .
docker compose up documents
```
