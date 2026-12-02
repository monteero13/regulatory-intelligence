# Testing the whole system

From automated checks to the full live flow with Azure OpenAI. Commands run from the repository root.

## 1. Configure `.env`

```bash
cp .env.example .env      # if you do not have one yet; never commit .env
```

| Variables | Value |
|---|---|
| `POSTGRES_*`, `RABBITMQ_*` | any local passwords (`POSTGRES_HOST_PORT` if 5432 is taken) |
| `PAGECRAWL_BASE_URL`, `PAGECRAWL_TOKEN_ENCRYPTION_KEY` | `https://pagecrawl.io`; key from `uv run python -m ingestion.accounts generate-key` |
| `PAGECRAWL_API_TOKEN` | your token (live PageCrawl test only) |
| `LLM_PROVIDER=azure_openai`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_API_VERSION`, `LLM_DEPLOYMENT` | Azure OpenAI resource |
| `LLM_SCREENING_ENABLED=true`, `PDF_AGENT_ENABLED=true`, `LLM_SELECTION_ENABLED=true` | turn on PDF screening, the PDF MCP agent and the browser LLM fallback |
| `WORKFLOW_CONSUMER_ENABLED=true` | orchestrator starts consuming `change.normalized` |
| `LLM_INPUT_COST_PER_1K_TOKENS`, `LLM_OUTPUT_COST_PER_1K_TOKENS` | optional, for cost metrics |

Knowledge: until the MongoDB MCP adapter exists, the orchestrator uses `infrastructure/knowledge/example-context.json` (example technologies/parameters). Edit it with your department's real terms to test relevance meaningfully.

## 2. Start everything

```bash
uv sync --all-packages
docker compose --profile test up -d --build --wait     # all services + fixture site
docker compose ps                                       # everything "healthy"
for p in 8001 8002 8003 8004; do curl -s localhost:$p/ready; echo; done
curl -s localhost:8005/health                           # PDF MCP server
```

If fixture pages return 404 after switching git branches: `docker compose --profile test up -d --force-recreate fixture-site`.

## 3. Automated checks (no LLM needed)

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest                                                       # unit
uv run --env-file .env pytest -m integration tests/integration -v   # real infrastructure, e2e trace
docker run --rm -v "$PWD/infrastructure/prometheus":/rules -w /rules \
  --entrypoint promtool prom/prometheus:v3.15.1 test rules alerts_test.yml
```

## 4. Live external dependencies

```bash
uv run --env-file .env pytest -m pagecrawl_live tests/integration -v   # PageCrawl API (read-only)
uv run --env-file .env pytest -m llm_live tests/integration -v         # one real Azure classification
```

## 5. Components one by one

**PDF MCP server from Claude Code.** `.mcp.json` registers `regulatory-pdf` (`http://localhost:8005/mcp`). Restart Claude Code in this repo, approve the server, then ask e.g.:
> Open http://fixture-site/docs/arrete-2026-14-fr.pdf with regulatory-pdf, find the NOx emission limit for gas boilers and tell me the page.

**Document screening (fast path vs agent):**
```bash
for doc in amendment-2026-14.pdf arrete-2026-14-fr.pdf guidance-annex-2.pdf; do
  curl -s localhost:8004/v1/screenings -H 'Content-Type: application/json' -d "{
    \"execution_id\":\"manual\",\"correlation_id\":\"manual\",\"change_id\":\"manual\",\"account_id\":\"me\",
    \"document_url\":\"http://fixture-site/docs/$doc\",
    \"technologies\":[\"gas boilers\"],\"parameters\":[\"NOx limit\"]}" \
  | python3 -c "import sys,json; r=json.load(sys.stdin); print(r['document_url'].split('/')[-1], r['status'], r['relevant'], r.get('method'), r['pages_screened'])"
done
```
Expected: English amendment → `fast`, relevant; French arrêté → `agent`, relevant (pages it read); annex II → not relevant.

**Browser investigation:**
```bash
curl -s localhost:8003/v1/investigations -H 'Content-Type: application/json' -d '{
  "execution_id":"manual","correlation_id":"manual","change_id":"manual","account_id":"me",
  "source_url":"http://fixture-site/index.html","hints":["View amendment details"]}' | python3 -m json.tool | head -40
```

## 6. Full pipeline (orchestrator + all services + Azure)

Inject a change exactly as ingestion stores it; the real relay publishes it and the whole workflow runs:

```bash
uv run --env-file .env python scripts/simulate_change.py \
  --url http://fixture-site/index.html \
  --removed "View amendment details (draft)" --added "View amendment details"
# prints change_id and trace URL
docker compose logs -f orchestrator browser documents      # watch it run
curl -s localhost:8002/v1/traces/<change_id> | python3 -m json.tool
```

The trace shows the change, the event, execution attempts, the assessment (classification, model, prompt), the browser investigation (screenshots, MCP calls) and the screened documents.

### Acceptance scenarios (ROADMAP §5)

Outcomes that depend on the LLM (e.g. whether a change is judged `AMBIGUOUS` and investigated) can vary with the model and your knowledge terms; the trace always shows why.

| Scenario | How | Expected in the trace |
|---|---|---|
| Technical footer change | `--removed "© 2025 Ministry" --added "© 2026 Ministry"` | `TECHNICAL_NOISE`, no LLM call |
| Unrelated change | text unrelated to your knowledge terms | `NOT_RELEVANT` |
| Relevant change | `--added "NOx limit for gas boilers lowered to 3 mg/m3"` | `RELEVANT` with evidence |
| Ambiguous / modal | `--added "View amendment details"` | investigation with `MODAL`, screenshot, amendment PDF screened |
| Diagram | `--added "Phase 1: 2027"` | `DIAGRAM` content extracted |
| Dedicated page | `--added "Read the full implementation guidance"` | `DEDICATED_PAGE`, annex PDFs screened (French one via `agent`) |
| PDF without relevant content | annex II in the dedicated-page run | screening `relevant=false` |
| MCP unavailable | `docker compose stop pdf-mcp` (or `browser`) then simulate | `PENDING_REVIEW`/`relevant=null`, never `NOT_RELEVANT`; start it again after |
| Workflow interrupted | simulate, then `docker compose restart orchestrator` during the run | attempts show `RESUMED`, nodes not repeated |
| Duplicate event | republish the same event (e.g. set `published_at: null` on its outbox entry in Mongo) | attempt `DUPLICATE`, one assessment |

## 7. Live PageCrawl flow

PageCrawl must monitor **public** URLs (it cannot reach the fixture site).

```bash
docker compose exec ingestion python -m ingestion.accounts add <your_account_id>   # token prompt
docker compose exec ingestion python -m ingestion.accounts list
docker compose logs -f ingestion     # polling every POLL_INTERVAL_SECONDS
```

New checks become changes → `change.normalized` → the same pipeline. Get change ids from the logs (`change_id`) or Mongo `changes`, then use the trace API.

## 8. Observability

- Prometheus: http://localhost:9090 (Alerts tab; try `ri_orchestrator_workflow_runs_total`, `ri_llm_tokens_total`, `ri_llm_cost_total`, `ri_browser_mcp_calls_total`).
- RabbitMQ: http://localhost:15672 (queue `orchestrator.change.normalized` and its `.dlq`).
- Each service: `GET /metrics`, JSON logs with `correlation_id` = `change_id`.

## 9. Clean up

```bash
docker compose --profile test down          # keep data
docker compose --profile test down -v       # also delete volumes (Mongo, Postgres, RabbitMQ, artifacts)
```
