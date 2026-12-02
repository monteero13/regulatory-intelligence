# ADR 0010 — Document screening with PyMuPDF

**Estado:** Aceptado (2026-12-02)

## Contexto
Fase 5: descargar los documentos que descubre el browser, validarlos, extraer texto por página con PyMuPDF y decidir con un LLM si contienen información regulatoria relevante, sin enviar documentos grandes completos al modelo.

## Decisión

### Licencia
- **PyMuPDF tiene licencia dual AGPL-3.0 / comercial de Artifex.** CLAUDE.md lo exige para la Fase 5.
- **Decisión (2026-12-02): se usa bajo AGPL-3.0.** Consecuencia: si la plataforma se ofrece por red a terceros, debe ponerse a su disposición el código fuente correspondiente bajo AGPL-3.0. Si en el futuro se requiere código cerrado, habrá que adquirir la licencia comercial o sustituir la librería; el uso está aislado en `documents/extraction.py`.

### API
- `POST /v1/screenings` (`contracts.screening`, v1), síncrona, un documento por petición: un documento fallido nunca afecta a otro.
- Estados: `SCREENED`, `UNSUPPORTED` (no PDF, cifrado, demasiado grande o largo, host bloqueado), `NO_TEXT` (escaneado; OCR post-MVP), `FAILED` (descarga o LLM). `relevant` es `true`, `false` o `null` (indeciso → revisión humana); todo lo que no sea `SCREENED` es `null`.

### Descarga (frontera de confianza)
- Solo http(s). Hosts que resuelven a IPs no públicas bloqueados (SSRF) salvo `ALLOWED_PRIVATE_HOSTS` (solo la web de prueba). Redirecciones seguidas a mano y revalidadas, máximo 3.
- Límite de tamaño en streaming (`MAX_DOCUMENT_BYTES`, 25 MB) y firma `%PDF-` obligatoria.
- Limitación conocida: la resolución DNS se comprueba antes de la petición (no cubre DNS rebinding).

### Extracción y selección
- Texto por página (1-based), máximo `MAX_PAGES` (500). Fragmentos de páginas completas hasta `CHUNK_CHARS` (6000) que conservan el rango de páginas; una página larga se parte manteniendo su número.
- Al LLM van como máximo `MAX_CHUNKS` (8): el primero (título/ámbito) y los que contienen términos del conocimiento (tecnologías y parámetros).
- `coverage_complete=false` si quedan fragmentos con términos sin enviar; entonces un «no relevante» se convierte en `null`.

### Revisión LLM (`screen_document/v1`)
- Salida estructurada: `relevant`, explicación, hallazgos (`TECHNOLOGY`, `PARAMETER`, `REQUIREMENT`, `DATE`, `THRESHOLD`, `REFERENCE`) con cita literal y página.
- Verificación: la cita debe estar en el texto de esa página; tecnologías y parámetros deben estar en el conocimiento. Hallazgos no verificables se descartan; `relevant=true` sin hallazgo verificado → `null`; `false` con hallazgos descartados → `null`.
- Fallo del LLM tras reintentos acotados → `FAILED`, `relevant=null`, no se cachea.

### Persistencia y deduplicación (MongoDB, propietario: documents)
- `documents`: `_id` = SHA-256 del contenido, URLs que lo sirvieron, referencia de almacenamiento, páginas, metadatos.
- `screenings`: `_id` = hash(documento, términos, prompt, modelo). Un documento idéntico con el mismo contexto se reutiliza (`reused=true`) sin volver a llamar al LLM.
- `document_changes`: relación documento ↔ cambio por `execution_id`.
- El PDF se guarda en el almacén de artefactos (`artifact://documents/<sha256>/document.pdf`).

### Orchestrator
- `HttpScreener` (`DOCUMENTS_URL`); la petición incluye tecnologías y parámetros del contexto ya recuperado. El estado guarda solo un resumen (estado, `relevant`, ids, referencias, nº de hallazgos); las citas viven en `screenings`.
- Servicio no disponible → `relevant=null` para ese documento → `PENDING_REVIEW`.

## Consecuencias
- La misma URL se vuelve a descargar en cada ejecución (el contenido puede cambiar); lo costoso (LLM) se deduplica por hash.
- OCR y extracción avanzada (Docling) quedan para después del MVP.
