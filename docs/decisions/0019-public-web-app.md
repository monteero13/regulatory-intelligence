# ADR 0019 — Public-facing web app (services/web)

**Estado:** Aceptado (2026-12-03)

## Contexto
El dashboard de Streamlit sirve para operar el sistema, pero no para que los analistas de cumplimiento revisen cambios y comprueben por qué se valoraron así.

## Decisión
- Nuevo servicio `web`: HTML/CSS/JS estático sin framework ni compilación, servido por nginx, en inglés. Diseño en `PRODUCT.md`, `DESIGN.md` y `.impeccable/`.
- API de solo lectura en el orquestador (que ya ofrecía la traza): `GET /v1/changes` (cambios recientes con su valoración y los pasos de la última ejecución), `GET /v1/changes/{id}/diff`, `GET /v1/artifacts?ref=` (artefactos del volumen montado en solo lectura; el texto siempre como `text/plain` y `nosniff`, sin salir de la raíz del almacén).
- nginx solo permite `GET` hacia la API y aplica una CSP de mismo origen. El contenido de webs, PDF y modelo se pinta como texto.
- Sin autenticación: solo en `127.0.0.1`. Streamlit sigue como consola técnica.

## Consecuencias
- Exponerla fuera de local exige añadir autenticación antes.
- La lista filtra en el navegador (hasta 500 cambios); con más volumen habrá que paginar en la API.
