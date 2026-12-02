# ADR 0011 — End-to-end traceability

**Estado:** Aceptado (2026-12-02)

## Contexto
Fase 6: cada decisión regulatoria debe ser reproducible y auditable; una ejecución fallida debe poder diagnosticarse; deben registrarse versiones de modelo, prompt y herramientas.

## Decisión

### Identificadores
- `correlation_id` = `change_id` desde ingestion (evento, cabecera `X-Correlation-ID`, peticiones al browser y documents, todos los registros).
- `execution_id` = UUIDv5(`change_id`) = `thread_id` del checkpoint.

### Registros por servicio (un único escritor por colección, ADR 0003)
| Colección | Servicio | Qué aporta |
|---|---|---|
| `changes`, `outbox` | ingestion | cambio detectado y evento publicado (`published_at`) |
| `executions` | orchestrator | **historial de intentos**: `event_id`, nº de reintento, resultado (`COMPLETED`, `RESUMED`, `DUPLICATE`, `FAILED`), error, duración; últimos 50 |
| `assessments` | orchestrator | resultado final, errores por nodo, `classifier`, `prompt_version` |
| `investigations` | browser | petición, respuesta completa, **metadatos de cada llamada MCP** (herramienta, ok, duración, hora), versión del servidor Playwright MCP, contrato del adaptador, modelo/prompt del selector LLM |
| `documents`, `screenings`, `document_changes` | documents | documento por hash, revisión (modelo, prompt, hallazgos), relación documento ↔ cambio (también si la revisión falla) |
| checkpoints (PostgreSQL) | orchestrator | recuperación; no es fuente de verdad de negocio |

- Registrar el historial nunca altera el procesamiento del mensaje (fallo de registro → log).
- Una investigación que no puede guardarse no se devuelve (HTTP 500 → el orchestrator la trata como no disponible).

### Consulta
- `GET /v1/traces/{change_id}` (orchestrator, solo lectura): cambio (sin diff), eventos, ejecución, assessment, investigaciones (sin extractos) y documentos con su revisión; `correlation_ids` permite verificar que todo comparte el mismo identificador.

### Contratos
- `InvestigationResponse` v1.1 añade `investigation_id` y `tooling` (opcionales, compatibles; fixture v1.0 en tests).

### Logs
- Logs JSON en todos los servicios, incluidos los de acceso de uvicorn, con `service` y el contexto de traza.

## Consecuencias
- Las métricas, el tracing distribuido y las alertas siguen en la Fase 8.
- La API de trazas es de diagnóstico interno: no debe exponerse fuera de la red de servicios sin autenticación.
