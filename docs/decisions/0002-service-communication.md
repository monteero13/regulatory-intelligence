# ADR 0002 — Comunicación entre servicios

**Estado:** Aceptado (2026-12-02)

## Contexto
ROADMAP §2.3 propone eventos `investigation.requested/completed` y `document.screening.*`, pero un nodo LangGraph necesita el resultado de la investigación para decidir la siguiente arista. Un modelo puramente por eventos exige `interrupt` + reanudación del grafo al llegar el evento de respuesta.

## Decisión
- **RabbitMQ** para ingestion → orchestrator (`change.normalized`) y para los eventos `workflow.completed` / `workflow.failed`.
- **HTTP síncrono versionado** (`/v1/...`) para orchestrator → browser y orchestrator → documents en el MVP, con timeout explícito y reintentos acotados en el nodo que llama.
- Los artefactos grandes (screenshots, PDF) nunca viajan en mensajes ni respuestas: se devuelven referencias de storage.

## Consecuencias
- Grafo más simple: el nodo `investigate_change` espera la respuesta con límite de tiempo.
- Si las investigaciones superan timeouts razonables, se migrará a eventos + `interrupt` de LangGraph (nuevo ADR).
- El servicio browser no necesita RabbitMQ en el MVP.
