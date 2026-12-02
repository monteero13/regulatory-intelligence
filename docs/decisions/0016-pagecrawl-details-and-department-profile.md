# ADR 0016 — PageCrawl change details and department interest profile

**Estado:** Aceptado (2026-12-02)

## Contexto
Para analizar un cambio hace falta ver todo lo que PageCrawl sabe de él (no solo el diff), y para decidir el interés hace falta un perfil claro del departamento. Las tecnologías y parámetros registrados en la base de conocimiento corporativa se reservan para la fase de identificación de parámetros.

## Decisión

### Detalles de PageCrawl (`ingestion/enrich.py`)
Con cada cambio nuevo, y mediante `python -m ingestion.enrich` para los existentes, ingestion guarda en `changes.pagecrawl_details` (endpoints de la especificación oficial):
- puntuación de prioridad IA, % de diferencia visual, enlace a la página en PageCrawl;
- texto **antes y después** de cada elemento vigilado (lectura del check anterior en el historial);
- diff en Markdown (`diff.markdown`);
- imágenes en el almacén de artefactos: `before-after.jpg` (antes/después lado a lado, con el cambio recuadrado; el PNG de marcador «sin comparación» se trata como no disponible), `diff.png` (tarjeta con resumen IA y diff) y `diff` (diff visual).
Cada pieza es opcional; los fallos se registran en `errors` y nunca impiden guardar el cambio.

### Perfil de intereses (`infrastructure/knowledge/department-profile.json`, BORRADOR)
- Alcance: equipos radio, equipos no radio y certificación de productos (homologación, evaluación de la conformidad, etiquetado, registro).
- Criterios «relevante cuando / no relevante cuando», tecnologías y parámetros con **sinónimos y traducciones** (EN/ES/FR/MS) agrupados como `a / b / c`, y ejemplos de cambios relevantes e irrelevantes.
- ~900 tokens: cabe con holgura en modelos de 8K de contexto.
- La revisión de PDF recibe los sinónimos como **términos individuales** (`knowledge_terms`); el contrato de revisión admite hasta 100 términos por lista (v1.1, compatible).

### Verificación de citas
Las citas se comparan ignorando mayúsculas, espacios, formas Unicode compatibles y **puntuación tipográfica** (“ ” ’ – —), que los modelos reescriben al citar. Las palabras deben coincidir: una paráfrasis sigue rechazándose.

### Reproceso
`scripts/reprocess.py --account <id> | --change-id <id>` borra el checkpoint de la ejecución y reencola su evento para volver a evaluar con un perfil o modelo nuevos; el historial (intentos, nodos, llamadas al LLM) se conserva.

## Consecuencias
- El perfil es un borrador generado: debe revisarlo el departamento.
- Las imágenes ocupan espacio en el almacén de artefactos (≈ 3 imágenes por cambio).
