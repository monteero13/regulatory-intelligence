# ADR 0018 — Detail documents vs attached documents; client identification

**Estado:** Aceptado (2026-12-03)

## Contexto
ADR 0017 revisaba con el agente PDF todos los documentos encontrados al investigar, incluidos los enlazados desde la página vigilada (que es un listado con los PDF de todos los avisos). Eso mezclaba documentos ajenos al cambio en la decisión. Además, varias webs reguladoras rechazaban al cliente automatizado (403/500).

## Decisión
- **Documento de detalle**: cuando el propio cambio *es* un documento (la URL vigilada es un PDF, o el elemento cambiado en el listado enlaza directamente a un PDF), se revisa con el MCP de PDF para decidir su interés sin procesar el documento entero. Contrato `InvestigationResponse` v1.2: `detail_document_refs` (opcional, compatible).
- **Documentos adjuntos o enlazados** desde la vista detallada (página, modal, diagrama): solo se **recopilan** (`final_result.document_refs`) para la futura identificación de parámetros; no intervienen en la decisión de relevancia.
- Los PDF enlazados desde la página vigilada que no son el elemento cambiado solo se registran como URL descubiertas.
- Sin documento de detalle, la reevaluación decide con el texto de la vista detallada.
- **Identificación del cliente** (decisión del usuario): `BROWSER_USER_AGENT` en `.env` identifica al navegador (Playwright MCP `--user-agent`) y a las descargas de documentos como un navegador de escritorio. Solo identificación: sin suplantación de huella, sin resolver CAPTCHAs, mismos límites de navegación y frecuencia. Debe usarse solo si los términos de los sitios vigilados lo permiten; quitar la variable lo desactiva en las descargas.

## Consecuencias
- Menos llamadas al agente PDF y decisiones no contaminadas por documentos de otros avisos.
- Los documentos recopilados pueden incluir enlaces comunes del sitio (licencias, formularios del pie de página); se filtrarán en la fase de identificación de parámetros.
- Algunos sitios siguen bloqueando las descargas (Austelco, 403) pese al user-agent.
