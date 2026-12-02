# ADR 0012 — Observability

**Estado:** Aceptado (2026-12-02)

## Contexto
Fase 8: salud operativa, trazabilidad entre servicios, errores identificables, backlog de colas observable, métricas de procesamiento y alertas ante fallos críticos, sin introducir infraestructura que el MVP no necesita.

## Decisión

### Métricas (Prometheus)
- `prometheus-client` en `common`: `/metrics` en los cuatro servicios, prefijo `ri_`, etiqueta `job` = servicio (la pone Prometheus).
- HTTP: `ri_http_requests_total{method,route,status}` y `ri_http_request_duration_seconds` por **plantilla de ruta** (cardinalidad acotada).
- LLM (callback de LangChain en `common.llm`, igual para orchestrator, browser y documents): `ri_llm_calls_total{model,outcome}`, `ri_llm_call_duration_seconds`, `ri_llm_tokens_total{model,kind}` y `ri_llm_cost_total{model}` con precios configurables (`LLM_INPUT_COST_PER_1K_TOKENS`, `LLM_OUTPUT_COST_PER_1K_TOKENS`; 0 = sin coste).
- Negocio:
  | Servicio | Métricas |
  |---|---|
  | ingestion | cambios guardados por cuenta, peticiones/latencia a PageCrawl por operación y estado, fallos de polling (ciclo/cuenta/página), eventos publicados, `ri_ingestion_outbox_pending` |
  | orchestrator | ejecuciones por resultado (`COMPLETED`, `RESUMED`, `DUPLICATE`, `FAILED`, `UNREADABLE`), duración, assessments por estado final, errores por nodo |
  | browser | investigaciones por estado y selección, duración, llamadas MCP y latencia por herramienta |
  | documents | revisiones por estado/relevancia/reutilización, duración, tamaño de documentos |
- Colas: plugin Prometheus nativo de RabbitMQ (`/metrics/detailed?family=queue_coarse_metrics`), sin código propio.

### Alertas
- Reglas en `infrastructure/prometheus/alerts.yml`: `ServiceDown`, `DeadLetterQueueNotEmpty`, `QueueBacklog`, `OutboxBacklog`, `PageCrawlPollingFailing`, `WorkflowRunsFailing`, `AssessmentsInError`, `LLMCallsFailing`, `PlaywrightMCPErrorRate`.
- Validadas con `promtool check` y con tests unitarios de reglas (`alerts_test.yml`); un test de pytest garantiza que toda métrica usada en las reglas existe en el código.
- Prometheus (`prom/prometheus:v3.15.1`) evalúa las reglas; las alertas son visibles en su UI. **El envío (Alertmanager → correo/Slack/Teams) queda pendiente de definir el destino.**

### Logs y trazas
- Logs JSON en todos los servicios (incluido el acceso de uvicorn) con `service`, `correlation_id`, `execution_id`, `change_id`, `account_id`.
- Trazabilidad entre servicios por `correlation_id` + `GET /v1/traces/{change_id}` (ADR 0011). **OpenTelemetry/tracing distribuido queda para después del MVP**: los IDs de correlación y la API de trazas cubren el diagnóstico actual sin añadir colector ni backend.

## Consecuencias
- Métricas en memoria por proceso: correctas con un worker de uvicorn por contenedor (configuración actual). Con varios workers habría que usar el modo multiproceso de `prometheus-client`.
- Paneles (Grafana) y métricas por cuenta/coste de negocio se tratan en la Fase 9.
