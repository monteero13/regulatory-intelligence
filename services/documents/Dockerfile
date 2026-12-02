# Build context: repository root.  docker build -f services/documents/Dockerfile .
FROM python:3.13-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY . .
RUN uv sync --frozen --no-dev --no-default-groups --no-editable --package documents

FROM python:3.13-slim-bookworm
RUN useradd --system --uid 10001 app \
    && mkdir -p /data/artifacts && chown app /data/artifacts
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "documents.main:build_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
