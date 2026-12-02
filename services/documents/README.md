# documents

Downloads and validates documents discovered by the browser, extracts text per page with PyMuPDF and screens them with an LLM for regulatory relevance. Docling is post-MVP and requires explicit approval. Must not implement PageCrawl polling or browser automation. Decisions: [ADR 0010](../../docs/decisions/0010-document-screening.md).

> **License:** PyMuPDF is used under **AGPL-3.0** (decision recorded in ADR 0010). Offering the platform over a network to third parties requires making the corresponding source available under AGPL-3.0.

| Module | Responsibility |
|---|---|
| `download.py` | safe download: http(s) only, SSRF guard, bounded redirects, streamed size limit, PDF signature |
| `extraction.py` | PyMuPDF page text, page-preserving chunks, chunk selection by knowledge terms |
| `screener.py` | LLM screening (`screen_document/v1`) and verification of every finding |
| `service.py` | pipeline, status mapping, coverage rule, reuse by content hash |
| `repository.py` | `documents`, `screenings`, `document_changes` |
| `main.py` | `POST /v1/screenings`, health/readiness |

## API

`POST /v1/screenings` — `contracts.screening` (see [docs/contracts/screening-api.md](../../docs/contracts/screening-api.md)). Business outcomes always return 200 with a `status`; 422 for invalid requests; 500 only for infrastructure failures.

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `ENVIRONMENT` | yes | | `dev` \| `test` \| `prod` |
| `MONGODB_URI` / `MONGODB_DATABASE` | yes / no | / `ri_business` | |
| `ARTIFACTS_DIR` | yes | | artifact storage root |
| `MAX_DOCUMENT_BYTES` | no | 26214400 | download limit |
| `MAX_PAGES` | no | 500 | |
| `DOWNLOAD_TIMEOUT_SECONDS` | no | 60 | |
| `ALLOWED_PRIVATE_HOSTS` | no | empty | comma-separated; dev Compose allows `fixture-site` only |
| `CHUNK_CHARS` / `MAX_CHUNKS` | no | 6000 / 8 | text sent to the LLM is bounded |
| `LLM_SCREENING_ENABLED` | no | false | requires `LLM_*`; disabled → documents end `FAILED` after validation |

## Endpoints

- `GET /health` — liveness.
- `GET /metrics` — Prometheus metrics (ADR 0012).
- `GET /ready` — MongoDB reachable and artifact directory writable.

## Commands

```bash
uv run pytest services/documents
uv run python scripts/make_fixture_pdfs.py            # regenerate fixture PDFs
docker compose --profile test up -d --build
uv run --env-file .env pytest -m integration tests/integration/test_documents_screening.py -v
```
