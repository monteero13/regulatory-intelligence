# ADR 0008 — LangGraph regulatory workflow

**Estado:** Aceptado (2026-12-02)

## Contexto
Fase 3: orquestar el flujo regulatorio con LangGraph, checkpoints en PostgreSQL, ejecución identificable, reintentos acotados y recuperación. El adaptador MCP de conocimiento y los servicios browser/documents aún no existen.

## Decisión

### Grafo (`orchestrator/graph.py`)
```
load_change → filter_technical_noise → retrieve_regulatory_context → classify_relevance
classify_relevance ─AMBIGUOUS / RELEVANT+SCREEN_DOCUMENTS→ investigate_change → discover_documents → screen_documents
todas las ramas → aggregate_findings → persist_results → END
```
- El ruido se filtra **antes** de consultar el conocimiento (resuelve la contradicción C2: más barato y determinista).
- `route_classification` es una arista condicional, no un nodo. `finalize_execution` se omite: `persist_results` cierra la ejecución.
- Reintentos acotados por nodo (`RetryPolicy`, solo errores transitorios) y timeout por nodo de E/S.

### Estado (`orchestrator/state.py`)
- Solo identificadores, metadatos y resultados serializados. El diff nunca entra en el estado: los nodos lo leen de `changes` por `change_id`.
- `execution_id` = UUIDv5(`change_id`) = `thread_id` del checkpoint.

### Decisión final (`nodes.decide`)
- Sin investigación: el estado de la clasificación.
- Investigación no completada → `PENDING_REVIEW`.
- Algún documento sin poder evaluarse → `PENDING_REVIEW`; algún documento relevante → `RELEVANT`.
- `RELEVANT` sin documentos relevantes sigue `RELEVANT`; `AMBIGUOUS` sin evidencia concluyente → `PENDING_REVIEW`.
- Conocimiento no disponible o fallo del LLM → `ERROR` (estado de ejecución `FAILED`), nunca `NOT_RELEVANT`.

### Idempotencia y recuperación (`orchestrator/runner.py`)
- Ejecución ya terminada para ese `thread_id` → `DUPLICATE`, no se hace nada.
- Ejecución interrumpida (checkpoint con nodos pendientes) → se reanuda desde el último checkpoint sin repetir los nodos ya completados.
- `assessments` (propietario: orchestrator) se escribe con `replace_one` por `_id = execution_id`.

### Consumo de eventos (`orchestrator/consumer.py`)
- Cola quorum `orchestrator.change.normalized` ligada a `ri.events` por `change.normalized`; DLQ `orchestrator.change.normalized.dlq` vía `ri.events.dlx` con `x-dead-letter-routing-key` = nombre de la cola.
- Mensaje ilegible → `reject(requeue=False)` → DLQ.
- Fallo técnico → reintento acotado gestionado por el consumidor: cabecera `x-ri-retry-count`, retraso creciente, republicación en la propia cola y después ack; al agotar `MESSAGE_MAX_ATTEMPTS` → DLQ. **Motivo:** en RabbitMQ 4.4, `nack(requeue=True)` no incrementa el contador de entregas de las colas quorum (verificado), así que `x-delivery-limit` solo cubre consumidores que mueren sin ack.
- La topología se declara siempre; el consumo solo arranca con `WORKFLOW_CONSUMER_ENABLED=true`. Mientras tanto los eventos esperan en la cola (y el outbox de ingestion ya puede vaciarse).
- `workflow.completed` / `workflow.failed` no se publican todavía: no tienen consumidor (regla del ADR 0004). El resultado de negocio está en `assessments`.

### Dependencias pendientes
- Conocimiento: `KNOWLEDGE_PROVIDER=static` lee un JSON en el formato interno (`infrastructure/knowledge/example-context.json`, **datos de ejemplo**) para desarrollo y e2e. `mcp` queda reservado al adaptador real.
- Browser y documents: `UnavailableInvestigator` / `UnavailableScreener` hasta las Fases 4 y 5; toda investigación termina en `PENDING_REVIEW`.

## Consecuencias
- Re-clasificar con el contenido investigado llega con el servicio browser (Fase 4).
- La configuración de modelo por nodo se añadirá cuando haya más de un nodo con LLM.
