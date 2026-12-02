# ADR 0005 — Versión de Python

**Estado:** Aceptado (2026-12-02)

## Contexto
CLAUDE.md pide Python 3.12+. El `pyproject.toml` inicial exigía `>=3.15`, versión demasiado reciente para garantizar wheels de PyMuPDF, psycopg, pydantic-core, Playwright y LangGraph.

## Decisión
Python **3.13** en todo el monorepo (`requires-python = ">=3.13,<3.14"`) e imágenes `python:3.13-slim`.

## Consecuencias
Revisar la subida a 3.14 cuando todas las dependencias nativas publiquen wheels estables.
