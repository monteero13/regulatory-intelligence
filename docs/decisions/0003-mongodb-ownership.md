# ADR 0003 — Propiedad de datos en MongoDB

**Estado:** Aceptado (2026-12-02)

## Contexto
MongoDB almacena tanto el conocimiento regulatorio (leído vía MongoDB MCP) como los datos de negocio. Compartir una base sin reglas acopla los servicios.

## Decisión
- Base de negocio `ri_business`, separada de la base de conocimiento regulatorio.
- Cada colección de negocio tiene un único servicio propietario (escritor). Propuesta inicial, a confirmar en la fase que introduce cada colección:
  - ingestion: `changes`
  - orchestrator: `assessments`, `executions`
  - browser: `investigations`
  - documents: `documents`, `screenings`
  - colecciones técnicas `outbox` / `inbox` en los servicios que las usen.
- Escritura de negocio con el driver `pymongo` (API async). MongoDB MCP solo para **lectura** de conocimiento, encapsulado en un adaptador del orchestrator.
- MongoDB corre como replica set de un nodo en desarrollo (`rs0`) para permitir transacciones (patrón outbox).

## Consecuencias
- Los nombres de colección de conocimiento no se inventan: se documentarán al inspeccionar el MCP real (Fase 2).
