# ingestion

Polls PageCrawl, normalizes detected changes, stores them in MongoDB and publishes `change.normalized` through a transactional outbox. Must not implement regulatory classification. Decisions: [ADR 0006](../../docs/decisions/0006-pagecrawl-ingestion.md).

## How it works

1. For every enabled account in `pagecrawl_accounts` (analyst = account), list its pages (`GET /api/pages?folder=*`).
2. For each page read the newest checks (`GET /api/pages/{id}/history?simple=1&take=N`), oldest first.
3. Skip `status=initial` (first capture) and checks already stored (`change_id` = UUIDv5 of account, page and check).
4. Fetch the text diff (`diff.patch`), truncate it to `MAX_DIFF_CHARS`, and store the change plus its outbox event in one MongoDB transaction.
5. The outbox relay publishes pending events to exchange `ri.events` (routing key = event type) with publisher confirms. Unroutable events (no bound queue yet) stay pending.

A failing account or page is logged and skipped; the next cycle retries it. HTTP 429 honors `Retry-After`; 5xx and network errors retry with bounded backoff.

| Module | Responsibility |
|---|---|
| `pagecrawl.py` | REST client and models (documented fields only) |
| `normalize.py` | pure mapping check → `DetectedChange` → event |
| `repository.py` | `changes` + `outbox` persistence |
| `publisher.py` | outbox relay to RabbitMQ |
| `worker.py` | polling loop |
| `accounts.py` | encrypted account tokens + CLI |

## Collections (owner: ingestion)

| Collection | Content |
|---|---|
| `pagecrawl_accounts` | `_id` = account_id, `token_encrypted` (Fernet), `workspace_id`, `enabled` |
| `changes` | `_id` = change_id, account, URL, timestamps, `summary` (PageCrawl AI summary), `diff`, `diff_truncated`, PageCrawl ids/status |
| `outbox` | serialized event, `published_at` (null while pending) |

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `ENVIRONMENT` | yes | | `dev` \| `test` \| `prod` |
| `MONGODB_URI` | yes | | replica set required (transactions) |
| `MONGODB_DATABASE` | no | `ri_business` | |
| `RABBITMQ_URL` | yes | | |
| `PAGECRAWL_BASE_URL` | yes | | `https://pagecrawl.io` |
| `PAGECRAWL_TOKEN_ENCRYPTION_KEY` | yes | | Fernet key; losing it makes stored tokens unreadable |
| `POLL_INTERVAL_SECONDS` | no | 300 | ≥ 10 |
| `PAGECRAWL_HISTORY_TAKE` | no | 20 | checks read per page and cycle |
| `PAGECRAWL_MAX_RETRIES` | no | 3 | |
| `PAGECRAWL_TIMEOUT_SECONDS` | no | 30 | |
| `MAX_DIFF_CHARS` | no | 100000 | |
| `OUTBOX_INTERVAL_SECONDS` / `OUTBOX_BATCH_SIZE` | no | 5 / 100 | |

## Managing accounts

```bash
uv run python -m ingestion.accounts generate-key          # once, put it in .env
docker compose exec -T ingestion python -m ingestion.accounts add <account_id> [--workspace-id N] <<< "$TOKEN"
docker compose exec ingestion python -m ingestion.accounts add <account_id>   # interactive prompt
docker compose exec ingestion python -m ingestion.accounts list
docker compose exec ingestion python -m ingestion.accounts disable <account_id>
```

## Endpoints

- `GET /health` — liveness.
- `GET /metrics` — Prometheus metrics (ADR 0012).
- `GET /ready` — MongoDB and RabbitMQ reachable.

## Commands

```bash
uv run pytest services/ingestion
uv run --env-file .env pytest -m integration tests/integration -v
uv run --env-file .env pytest -m pagecrawl_live tests/integration -v   # real API, needs PAGECRAWL_API_TOKEN
docker build -f services/ingestion/Dockerfile -t ri-ingestion .
docker compose up -d --build ingestion
```

## Known limits

- More than `PAGECRAWL_HISTORY_TAKE` checks on one page between two cycles: the oldest are missed.
- Paused pages are not polled.
- Webhooks / hybrid mode are post-MVP (need a public endpoint).
