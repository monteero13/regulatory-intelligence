# ADR 0007 — Relevance classification and knowledge access

**Estado:** Aceptado parcialmente (2026-12-02). El adaptador MCP queda pendiente de inspeccionar el servidor real.

## Contexto
Fase 2: filtrar ruido técnico, recuperar contexto regulatorio vía MongoDB MCP y clasificar con un LLM configurable. El servidor MCP es interno, expuesto por HTTP en una URL privada; la base de conocimiento existe en otro MongoDB. Proveedor LLM: agnóstico vía LangChain.

## Decisión

### Filtro determinista (`orchestrator/noise.py`, `noise_filter/v1`)
- Un cambio es `TECHNICAL_NOISE` solo si **todos** los fragmentos cambiados del `diff.patch` cumplen una regla de ruido (banner de cookies, contador de visitas, copyright, tracking, sello de «última actualización»).
- Nunca es ruido: un número suelto (puede ser un umbral), texto regulatorio que menciona cookies/consentimiento/visitantes, diff ausente, vacío o truncado. Estos casos pasan a clasificación semántica.

### Clasificación LLM (`orchestrator/classifier.py`, prompt `classify_relevance/v1`)
- `init_chat_model` con `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY`; temperatura 0; salida estructurada.
- Proveedor confirmado: **Azure OpenAI** (`LLM_PROVIDER=azure_openai`, paquete `langchain-openai`). `LLM_BASE_URL` es el endpoint del recurso (`azure_endpoint`), `LLM_API_VERSION` es obligatorio y `LLM_DEPLOYMENT` es el nombre del deployment (por defecto `LLM_MODEL`). La configuración se valida al arrancar.
- El modelo solo decide `RELEVANT`, `NOT_RELEVANT` o `AMBIGUOUS`.
- Verificación posterior: cada cita de evidencia debe aparecer literalmente en el diff, el resumen o el conocimiento; un estado definitivo requiere evidencia; tecnologías y parámetros deben existir en el conocimiento recuperado. Si algo falla → `PENDING_REVIEW` + `HUMAN_REVIEW`, conservando la propuesta del modelo en la explicación.
- Timeout, salida inválida o error del proveedor → reintentos acotados (`LLM_MAX_ATTEMPTS`) y después `ERROR` + `RETRY`. Nunca `NOT_RELEVANT`.
- El contenido web va dentro de `<untrusted_change>`, el prompt prohíbe seguir instrucciones del contenido y se neutraliza el cierre del delimitador. El diff enviado se acota a `LLM_MAX_DIFF_CHARS`.
- La confianza es ordinal (`LOW`/`MEDIUM`/`HIGH`), no una probabilidad.
- Cada resultado registra `classifier` (modelo o versión del filtro) y `prompt_version`.

### Conocimiento regulatorio
- El orchestrator usa un modelo interno `RegulatoryContext` (`ContextItem`: tipo, referencia, contenido). El adaptador MCP traducirá la salida real del servidor a este modelo; no se asume ninguna herramienta ni colección.
- Antes de implementar el adaptador: `scripts/inspect_mcp.py` lista herramientas y esquemas reales del servidor (solo `initialize` + `list_tools`) y su salida se versiona en `docs/contracts/`.
- Transporte: HTTP (streamable) con el SDK oficial `mcp`. La base de conocimiento se indica con `KNOWLEDGE_DATABASE`. Autenticación: Bearer opcional (`KNOWLEDGE_MCP_TOKEN`) hasta conocer la del servidor.

## Consecuencias
- La persistencia de clasificaciones (`assessments`) y el cableado en el grafo se hacen en Fase 3.
- Cambiar de proveedor solo requiere configuración y, si no es OpenAI/Azure, su paquete de integración LangChain.
- `pytest -m llm_live` hace una clasificación real para validar la configuración (consume tokens).
