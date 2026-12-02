# ADR 0013 — regulatory-pdf MCP server and bounded screening agent

**Estado:** Aceptado (2026-12-02)

## Contexto
La revisión rápida de PDF (ADR 0010) envía al LLM solo los fragmentos que contienen literalmente los términos del departamento. En documentos de otros países el término no aparece tal cual («valeur limite d'émission de NOx» frente a «NOx limit»): el modelo solo veía la primera página y podía concluir «no relevante» → **falso negativo silencioso**. Se pidió además un servidor MCP desplegable en local para leer y consultar PDF sin saturar la ventana de contexto.

## Alternativas evaluadas
- `pymupdf4llm-mcp` (oficial de Artifex): una sola herramienta que convierte el PDF entero a Markdown (corte a 10.000 caracteres), solo stdio/SSE. No permite consultar por partes.
- `I-CAN-hack/pdf-mcp` (MIT): buen diseño de herramientas (info, índice, texto por páginas, imagen, búsqueda) pero rutas locales, stdio, y resultados sin límite (búsqueda con todos los aciertos, texto sin tope, formato json muy verboso).

## Decisión

### Servidor `regulatory-pdf` (`documents/mcp_server.py`, `documents/pdf_tools.py`)
- Herramientas y semántica de **I-CAN-hack/pdf-mcp** (atribución MIT en el código): `get_pdf_info`, `get_table_of_contents` (`parent`, `max_level`, recorte automático), `get_page_text` (`text`/`markdown`, sin cabeceras/pies), `get_page_image`, `search_text`.
- Añadido: `open_document(url)` con la descarga segura existente (SSRF, tamaño, firma PDF); documentos referenciados por `document_id` (SHA-256) en el almacén de artefactos compartido.
- **Salidas acotadas**: ≤ 10 páginas y ≤ 8000 caracteres por lectura con `next_page`; ≤ 50 aciertos con contexto ≤ 400; DPI ≤ 200; índice recortado con `hint`. Sin formato json de spans.
- Búsqueda sin mayúsculas **ni acentos**, contexto literal del original.
- Streamable HTTP, protección DNS-rebinding (`MCP_ALLOWED_HOSTS`), límite de sesiones. Contrato: `docs/contracts/pdf-mcp-tools.json`.
- Despliegue: servicio `pdf-mcp` en Compose con **la misma imagen** que documents (`python -m documents.mcp_server`), `http://localhost:8005/mcp`. Registrado en `.mcp.json` para Claude Code.

### Agente acotado (`documents/agent.py`, prompt `screen_document_agent/v1`)
- Se usa solo cuando la vía rápida no puede decidir: hay términos pero ninguno aparece literalmente, o quedan fragmentos con términos sin enviar. La vía rápida sigue siendo la normal (barata y predecible).
- Habla con `pdf-mcp` **por MCP**; solo herramientas de lectura (`get_pdf_info`, `get_table_of_contents`, `search_text`, `get_page_text`); el `document_id` lo fija el servicio (no puede abrir otros documentos).
- Presupuesto fijo de llamadas (`PDF_AGENT_MAX_TOOL_CALLS`, 8) y timeout; cada resultado se recorta antes de volver al modelo.
- Veredicto estructurado con la **misma verificación** (citas literales en el texto que el agente realmente leyó, tecnologías/parámetros del conocimiento). Fallo → `FAILED`, `relevant=null`.
- `ScreeningResponse.method` (`fast` | `agent`, opcional, v1.1); la revisión se cachea por versión de prompt.

## Consecuencias
- Coste: 1 llamada LLM en la vía rápida; hasta `max_tool_calls + 1` en el agente, solo para los casos dudosos.
- Requiere un modelo con tool calling (Azure OpenAI lo soporta). `PDF_AGENT_ENABLED` exige `LLM_SCREENING_ENABLED`.
- El renderizado de páginas (`get_page_image`) queda disponible para agentes multimodales y para Claude Code; el agente de revisión no lo usa todavía.
