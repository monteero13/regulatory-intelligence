# browser

Investigates ambiguous changes on regulatory websites through the Playwright MCP sidecar: modal, diagram and dedicated page scenarios. Stores screenshots and extracted text in artifact storage and returns references. Must not implement document extraction. Decisions: [ADR 0009](../../docs/decisions/0009-browser-investigation.md).

| Module | Responsibility |
|---|---|
| `playwright.py` | Playwright MCP adapter (session lifecycle, timeouts, parsing of the observed v0.0.86 responses) |
| `candidates.py` | deterministic candidates from the accessibility snapshot, scoring, URL canonicalization |
| `selector.py` | LLM fallback choosing among candidates only (`select_candidates/v1`) |
| `investigator.py` | bounded navigation engine (depth ≤ 3, ≤ 10 resources, same site) and evidence capture |
| `repository.py` | `investigations`: full record + MCP call metadata (ADR 0011) |
| `main.py` | `POST /v1/investigations`, tooling metadata, health/readiness |

## API

`POST /v1/investigations` — request/response: `contracts.investigation` (see [docs/contracts/investigation-api.md](../../docs/contracts/investigation-api.md)).

| Status | Meaning |
|---|---|
| 200 | `COMPLETED` or `FAILED` (source page unreachable / HTTP error) |
| 422 | invalid request |
| 503 | Playwright MCP unavailable |
| 504 | investigation exceeded `INVESTIGATION_TIMEOUT_SECONDS` |

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `ENVIRONMENT` | yes | | `dev` \| `test` \| `prod` |
| `ARTIFACTS_DIR` | yes | | artifact storage root (Docker volume in dev) |
| `MONGODB_URI` / `MONGODB_DATABASE` | yes / no | / `ri_business` | investigation records |
| `PLAYWRIGHT_MCP_URL` | yes | | e.g. `http://playwright-mcp:8931/mcp` |
| `MCP_CALL_TIMEOUT_SECONDS` | no | 30 | per tool call |
| `INVESTIGATION_TIMEOUT_SECONDS` | no | 180 | whole investigation |
| `MAX_ACTIONS_PER_PAGE` | no | 3 | interactions chosen per page |
| `LLM_SELECTION_ENABLED` | no | false | LLM fallback; requires `LLM_*` |

## Endpoints

- `GET /health` — liveness.
- `GET /metrics` — Prometheus metrics (ADR 0012).
- `GET /ready` — artifact directory writable, MongoDB reachable and Playwright MCP session can be opened.

## Commands

```bash
uv run pytest services/browser
docker compose --profile test up -d --build          # includes playwright-mcp and the fixture site
uv run --env-file .env pytest -m integration tests/integration/test_browser_investigation.py -v
KNOWLEDGE_MCP_URL=http://127.0.0.1:8931/mcp uv run python scripts/inspect_mcp.py   # re-inspect the MCP contract
```
