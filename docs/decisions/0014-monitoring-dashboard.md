# ADR 0014 — Monitoring dashboard

**Estado:** Aceptado (2026-12-02)

## Contexto
Se pidió un frontend (Flet, Reflex o Streamlit) para monitorizar todo el sistema: salud de servicios, colas, cambios, decisiones, investigaciones, documentos, métricas y alertas.

## Decisión
- **Streamlit**: Python como el resto del proyecto, orientado a paneles de datos, autorefresco nativo (`st.fragment(run_every=…)`), sin capa de frontend aparte. Flet y Reflex aportan más control de UI a costa de más código para un panel de solo lectura.
- Servicio `dashboard` (`services/dashboard`), **solo lectura**, en `http://localhost:8501` (ligado a 127.0.0.1, sin autenticación: no exponer fuera de la máquina).
- Fuentes: MongoDB (colecciones de negocio; los tokens de PageCrawl nunca se leen), API de trazas del orchestrator, API HTTP de Prometheus (métricas y reglas), API de gestión de RabbitMQ (colas/DLQ), `/ready` de cada servicio, volumen de artefactos montado en solo lectura (capturas y texto extraído).
- Una fuente caída se muestra como no disponible; nunca rompe la página.
- Páginas: Resumen (KPIs, servicios, colas, alertas, autorefresco), Evaluaciones (filtros + historial de ejecuciones), Traza (cambio, diff, intentos, clasificación con evidencias, investigación con capturas y llamadas MCP, documentos con hallazgos), Ingesta, Navegador, Documentos, Métricas (series de Prometheus), Alertas y colas. Seleccionar una fila con `change_id` abre su traza.
- `data.py` (acceso a datos, testeado) separado de `pages.py` (UI) y `app.py` (navegación).

## Consecuencias
- Añadir revisión humana (marcar `PENDING_REVIEW` como resuelto) requeriría escrituras y autenticación: queda fuera (Fase 9).
- Los logs siguen en `docker compose logs`; el dashboard no monta el socket de Docker por seguridad.
