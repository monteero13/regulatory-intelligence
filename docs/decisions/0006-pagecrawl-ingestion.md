# ADR 0006 — PageCrawl ingestion

**Estado:** Aceptado (2026-12-02)

## Contexto
Fase 1 recupera cambios de PageCrawl y publica eventos normalizados. Fuente del contrato: la especificación OpenAPI oficial (`https://pagecrawl.io/api/openapi.yaml`). Cada analista tiene su propia cuenta de PageCrawl con sus URLs.

## Decisión

### Cuentas
- **Analista = cuenta**: una cuenta de PageCrawl corresponde a un `account_id`. No existe un `analyst_id` separado (sustituye al `analyst_id` del modelo conceptual del ROADMAP).
- Colección `pagecrawl_accounts` (propietario: ingestion): `account_id`, `token_encrypted`, `workspace_id` (opcional), `enabled`.
- Los tokens se cifran con Fernet (`cryptography`); la clave llega por `PAGECRAWL_TOKEN_ENCRYPTION_KEY`. Nunca se registran en logs. Alta y baja mediante `python -m ingestion.accounts`.
- `country` es opcional (nullable): PageCrawl no lo proporciona y no se deduce del dominio.

### Recuperación
- Polling, según el patrón «API Polling (advanced)» de la especificación: `GET /api/pages?folder=*` y, por página, `GET /api/pages/{id}/history?simple=1&take=N`.
- Se descartan solo los checks con `status=initial` (captura inicial, no es un cambio). El resto se ingiere con su `status` de PageCrawl: el filtrado de ruido pertenece al orchestrator.
- El diff se obtiene de `GET /api/pages/{id}/checks/{checkId}/diff.patch` y se trunca a un máximo configurable (`diff_truncated`).
- HTTP 429: se respeta `Retry-After`; 5xx y errores de transporte: backoff exponencial; reintentos acotados. 401/403/404 no se reintentan.
- Webhooks (push) y el modo híbrido quedan para después del MVP: requieren un endpoint público.

### Idempotencia y publicación
- `change_id` determinista: UUIDv5 de `(account_id, page_id, check_id)`, usado como `_id`. Una inserción duplicada se ignora.
- El cambio y su registro de outbox se escriben en **una transacción** de MongoDB. Un relay publica el outbox en RabbitMQ (exchange `ri.events`, publisher confirms) y marca `published_at`. Entrega al menos una vez: los consumidores deduplican por `event_id`.
- El evento `change.normalized` v1 solo lleva referencias y metadatos; el diff completo se lee de `changes` (lectura permitida; ingestion es el único escritor).

## Consecuencias
- Si entre dos sondeos una página acumula más de `take` checks, se pierden los más antiguos: el intervalo de sondeo y `take` deben dimensionarse con la frecuencia de las páginas.
- Las páginas pausadas no se consultan (`folder=*` las excluye).
- Rotar la clave de cifrado requiere volver a cifrar los tokens (MultiFernet cuando haga falta).
