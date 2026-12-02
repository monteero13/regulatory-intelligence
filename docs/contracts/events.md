# Event contracts

Source of truth: `packages/contracts/src/contracts/events.py`. Decisions: [ADR 0004](../decisions/0004-event-envelope-and-rabbitmq-topology.md).

## Envelope (version 1)

| Field | Type | Rules |
|---|---|---|
| `event_id` | UUID | generated if omitted; idempotency key for consumers |
| `event_type` | string | dotted lowercase, e.g. `change.normalized`; also the routing key |
| `event_version` | int | ≥ 1; bump on breaking payload changes |
| `occurred_at` | datetime | timezone-aware, normalized to UTC; naive values rejected |
| `execution_id` | string | 1–128 chars |
| `correlation_id` | string | 1–128 chars |
| `account_id` | string | 1–128 chars |
| `payload` | object | event-specific Pydantic model; references only, never binaries |

Unknown fields are rejected and envelopes are immutable.

Example (`packages/contracts/tests/fixtures/envelope_v1.json`):

```json
{
  "event_id": "6f1d2c1e-8a4b-4c3e-9b1a-2f6d7e8c9a01",
  "event_type": "change.normalized",
  "event_version": 1,
  "occurred_at": "2026-12-02T10:15:00Z",
  "execution_id": "exec-001",
  "correlation_id": "corr-001",
  "account_id": "acc-001",
  "payload": {"change_id": "chg-001"}
}
```

## Event catalogue (MVP)

| Event | Producer | Consumer | Payload | Status |
|---|---|---|---|---|
| `change.normalized` | ingestion | orchestrator | `ChangeNormalizedV1` | v1 published and consumed |
| `workflow.completed` | orchestrator | — | to be defined in Phase 3 | planned |
| `workflow.failed` | orchestrator | — | to be defined in Phase 3 | planned |

Other event types listed in ROADMAP §2.3 are added only when a real consumer exists.

## `change.normalized` v1

Source: `packages/contracts/src/contracts/changes.py`. Fixture: `packages/contracts/tests/fixtures/change_normalized_v1.json`.

| Field | Type | Notes |
|---|---|---|
| `change_id` | UUID | UUIDv5(account, PageCrawl page, PageCrawl check); stable idempotency key |
| `source_url` | URL | monitored page |
| `detected_at` | datetime (UTC) | PageCrawl check `created_at` |
| `pagecrawl_page_id` | int | |
| `pagecrawl_check_id` | int | |
| `pagecrawl_status` | string | PageCrawl check status (`notified`, `ok`, `learned_noise`, …); never `initial` |

Envelope conventions for this event: `account_id` = PageCrawl account (analyst = account, ADR 0006); `correlation_id` = `change_id`; `execution_id` = ingestion run that produced it.

The diff and summary are **not** in the event: consumers read them from MongoDB `changes` by `change_id` (single writer: ingestion).

Delivery: exchange `ri.events` (topic, durable), routing key `change.normalized`, persistent messages with `message_id` = `event_id`. Published from a transactional outbox: at least once, possibly duplicated. Events stay in the outbox until a queue is bound to the routing key.

Consumption (orchestrator, ADR 0008): quorum queue `orchestrator.change.normalized`, DLQ `orchestrator.change.normalized.dlq`. Duplicates are absorbed by the workflow runner (`execution_id` = UUIDv5(`change_id`) = checkpoint thread). Unreadable messages go to the DLQ immediately; technical failures are retried `MESSAGE_MAX_ATTEMPTS` times via the `x-ri-retry-count` header, then dead-lettered.

## Compatibility rules

- Every published version keeps a JSON fixture under `packages/contracts/tests/fixtures/` and a test proving it still parses.
- Adding a required field or changing a field's meaning is a breaking change: new `event_version`, consumers handle both during migration.
