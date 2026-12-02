# ADR 0004 — Envelope de eventos y topología RabbitMQ

**Estado:** Aceptado (2026-12-02)

## Contexto
CLAUDE.md §4 y ROADMAP §2.3 exigen eventos versionados, entrega al-menos-una-vez, consumidores idempotentes, reintentos acotados y DLQ.

## Decisión
- Envelope común (`contracts.events.EventEnvelope`): `event_id`, `event_type`, `event_version` (entero ≥ 1), `occurred_at` (UTC), `execution_id`, `correlation_id`, `account_id`, `payload`. Campos extra prohibidos. Ver `docs/contracts/events.md`.
- Topología (se implementa en Fase 1):
  - exchange topic `ri.events`, routing key = `event_type`;
  - una quorum queue por consumidor `<servicio>.<event_type>`;
  - reintentos acotados con `x-delivery-limit` nativo de quorum queues y DLX `ri.events.dlx`.
- Idempotencia: colección `inbox` con índice único `(consumer, event_id)`. Publicación vía outbox en MongoDB.
- Catálogo MVP reducido: `change.normalized`, `workflow.completed`, `workflow.failed`. El resto de tipos del ROADMAP se definen cuando exista un consumidor real.
- Todo cambio de esquema requiere fixture versionada y test de compatibilidad.

## Consecuencias
- No se escribe lógica propia de reintentos en los consumidores.
- Cliente AMQP: `aio-pika`.
