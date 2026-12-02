# ADR 0015 — LLM interaction audit and per-node timeline

**Estado:** Aceptado (2026-12-02)

## Contexto
Para entender cómo analiza el modelo hay que ver, en cada paso del flujo, qué prompt recibió exactamente y qué respondió en bruto, no solo el resultado final ya validado.

## Decisión
- **`llm_interactions`** (MongoDB, append-only): un registro por llamada al LLM en orchestrator, browser y documents, mediante un callback de LangChain (`common/llm_audit.py`). Guarda servicio, propósito (`classify_relevance`, `select_candidates`, `screen_document`, `screen_document_agent`, `screen_document_agent_verdict`), modelo, versión de prompt, mensajes enviados (system/usuario/herramientas, ≤ 20.000 caracteres por mensaje), respuesta en bruto (texto o llamadas a herramientas), tokens, duración, error y el contexto de traza (`execution_id`, `change_id`, ...). **Excepción documentada a ADR 0003** (un escritor por colección): es solo de inserción, sin actualizaciones.
- **`node_events`** (MongoDB, propietario: orchestrator): cada ejecución de nodo del grafo (incluidos reintentos) con duración, resultado y un resumen acotado de lo que decidió.
- Ni la auditoría ni la línea de tiempo pueden romper una decisión: si su escritura falla, se registra en el log y el flujo sigue.
- La API de trazas devuelve `nodes` y `llm_interactions`; el dashboard muestra «Flujo por nodo y razonamiento del modelo» y una página «LLM».
- Solo se reutilizan revisiones de documentos **decididas** (`true`/`false`): una indecisa se reintenta en la siguiente ejecución.
- `PDF_AGENT_MAX_RESULT_CHARS` acota lo que cada herramienta devuelve al modelo del agente (p. ej. 1500 con un modelo local de 8K de contexto).

## Consecuencias
- Los prompts contienen texto de webs y PDF públicos y extractos de la base de conocimiento: el acceso a `llm_interactions` debe tratarse como el resto de datos de negocio.
- Volumen: ~1 documento por llamada LLM; definir retención si crece (Fase 9).
