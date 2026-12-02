# ADR 0017 — Investigate every substantive change, then reassess with evidence

**Estado:** Aceptado (2026-12-02)

## Contexto
La relevancia se decidía solo con el titular del cambio: el grafo investigaba únicamente los `AMBIGUOUS` (e ignoraba un `INVESTIGATE` recomendado por el modelo), y lo investigado nunca volvía a un LLM. Decisión del usuario: investigar siempre, salvo el ruido técnico.

## Decisión
- Flujo: `classify_relevance` (inicial, solo el cambio) → `investigate_change` para todo cambio sustantivo → `discover_documents` → `screen_documents` → **`reassess_with_evidence`** → `aggregate_findings`.
- Si la URL vigilada es un documento (pdf, doc, xls…), no se usa el navegador: va directamente a la revisión de documentos (PyMuPDF o agente MCP).
- `reassess_with_evidence` (prompt `reassess_with_evidence/v1`) da al LLM el cambio, la decisión inicial, el texto real de lo investigado (página, modales, diagramas, páginas de detalle; leído del almacén de artefactos montado en solo lectura) y el veredicto y hallazgos de cada PDF, acotado por `MAX_EVIDENCE_CHARS`. Las citas pueden venir de esa evidencia y se verifican contra ella.
- Decisión final: un PDF relevante → `RELEVANT`; si hay reevaluación, decide ella (`AMBIGUOUS` tras investigar o documentos sin decidir → `PENDING_REVIEW`); sin evidencia nueva: investigación fallida + inicial `RELEVANT`/`AMBIGUOUS` → `PENDING_REVIEW`; inicial `NOT_RELEVANT` se mantiene indicando que no hubo más evidencia.
- Dashboard: pestaña «Conversaciones con el modelo» por cambio, en formato chat (sistema, entrada con argumentos, respuesta, herramientas), agrupando los turnos del agente.

## Consecuencias
- Más tiempo y tokens por cambio (navegador + PDF + una llamada LLM más), a cambio de no decidir por titulares.
- Webs que bloquean clientes automatizados (403/500) impiden la investigación: el resultado lo refleja (`PENDING_REVIEW` o `NOT_RELEVANT` «sin más evidencia»). No se eluden protecciones de terceros sin una decisión explícita (permiso del sitio, identificación del cliente, o recuperar el contenido vía PageCrawl).
