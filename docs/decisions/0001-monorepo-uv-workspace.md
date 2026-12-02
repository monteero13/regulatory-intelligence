# ADR 0001 — Monorepo con uv workspace

**Estado:** Aceptado (2026-12-02)

## Contexto
Cuatro servicios desplegables de forma independiente (ingestion, orchestrator, browser, documents) comparten contratos y utilidades estables. El repositorio partía de un `uv init` con un único paquete `src/automation_crawler`.

## Decisión
- uv workspace con miembros `services/*` y `packages/*` y un único `uv.lock`.
- Cada servicio es un paquete Python propio con su `pyproject.toml`, `Dockerfile` y `README.md`.
- `packages/contracts`: solo contratos Pydantic estables (envelope de eventos, enums).
- `packages/common`: configuración base, logging JSON con contexto de correlación y app FastAPI con `/health` y `/ready`. Absorbe `observability` hasta que tracing/métricas (Fase 8) justifiquen separarlo.
- Un servicio nunca importa otro servicio; solo `packages/*`.
- Se elimina el paquete raíz `src/automation_crawler`.

## Consecuencias
- Versiones de dependencias coherentes entre servicios.
- Cada imagen instala solo su paquete: `uv sync --package <svc> --frozen --no-dev`.
- El contexto de build Docker es la raíz del repo (necesita `packages/`).
