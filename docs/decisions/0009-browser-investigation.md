# ADR 0009 — Browser investigation with Playwright MCP

**Estado:** Aceptado (2026-12-02)

## Contexto
Fase 4: investigar cambios ambiguos navegando la web regulatoria (modal, diagrama, página de detalle), capturar evidencias y descubrir documentos, con límites estrictos (CLAUDE.md §6).

## Decisión

### Servidor Playwright MCP
- Servidor oficial `mcr.microsoft.com/playwright/mcp:v0.0.86` como sidecar (`playwright-mcp` en Compose), transporte HTTP (`/mcp`), Chromium headless, perfil aislado en memoria por sesión, `--allowed-hosts` con puerto (la comprobación incluye el puerto de la cabecera `Host`).
- Contrato **inspeccionado, no supuesto**: `docs/contracts/playwright-mcp-tools.json` (25 herramientas, ninguna con `output_schema`). El adaptador (`browser/playwright.py`) documenta el comportamiento observado: resultados Markdown; un HTTP 404 no es error de herramienta (solo `- HTTP status: 404`); DNS/selector inexistente → `isError`; `browser_evaluate` → `### Result` + JSON; captura → imagen base64.
- Una sesión MCP por investigación; timeout por llamada; `browser_close` al terminar.

### Navegación híbrida acotada
- Candidatos deterministas del snapshot de accesibilidad: botones (disparadores de modal), botones dentro de `img` (elementos de diagrama) y enlaces del mismo sitio. Se puntúan contra las pistas (fragmentos del diff y resumen del cambio).
- Si ningún candidato encaja y `LLM_SELECTION_ENABLED=true`, un LLM elige **solo entre esos candidatos** (prompt `select_candidates/v1`, contenido web como dato no confiable). Un fallo del LLM no es fatal: se investiga solo la página fuente.
- Límites compartidos por toda la ejecución: profundidad ≤ 3, recursos ≤ 10 (cada página visitada e interacción cuenta), máximo de acciones por página, URLs canónicas deduplicadas (sin fragmento, puerto por defecto ni parámetros de tracking).
- Solo mismo dominio: los enlaces externos se registran en `discovered_urls` sin visitarse. Los documentos (pdf, doc, xls…) se registran como referencias (≤ 10) y nunca se abren aquí.

### Evidencias
- Capturas y texto visible completo en el almacén de artefactos (`common/storage.py`, volumen `artifacts-data`; referencias `artifact://<tipo>/<execution_id>/<nombre>`, compatible con S3 en el futuro).
- La respuesta incluye extractos acotados (≤ 2000 caracteres) y referencias; el estado del orchestrator guarda **solo referencias** (`summarize_investigation`).

### Contrato orchestrator → browser
- `POST /v1/investigations` (`contracts.investigation`, v1). `COMPLETED` / `FAILED` (p. ej. HTTP 404 o DNS en la página fuente).
- 503 si Playwright MCP no está disponible, 504 si se agota `INVESTIGATION_TIMEOUT_SECONDS`. El orchestrator los trata como dependencia no disponible → `PENDING_REVIEW`. Un 4xx es un error de contrato (no se reintenta).

## Consecuencias
- Re-clasificar con el contenido investigado (extractos por referencia) queda para una iteración posterior; hoy una investigación `AMBIGUOUS` sin documento relevante termina en `PENDING_REVIEW`.
- Actualizar la imagen de Playwright MCP exige volver a inspeccionar su contrato y repetir los tests de integración.
