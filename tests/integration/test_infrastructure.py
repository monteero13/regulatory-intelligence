"""Connectivity checks against the Compose environment.

Run:
    docker compose up -d --build
    uv run --env-file .env pytest -m integration tests/integration -v
Missing configuration or unreachable infrastructure fails the test (no silent skip).
"""

import asyncio
import os

import aio_pika
import httpx
import psycopg
import pytest
from pymongo import MongoClient

pytestmark = pytest.mark.integration

SERVICE_PORTS = {"ingestion": 8001, "orchestrator": 8002, "browser": 8003, "documents": 8004}


def test_mongodb_replica_set_ready() -> None:
    client: MongoClient[dict[str, object]] = MongoClient(
        "mongodb://localhost:27017/?directConnection=true", serverSelectionTimeoutMS=3000
    )
    try:
        assert client.admin.command("ping")["ok"] == 1
        assert client.admin.command("replSetGetStatus")["set"] == "rs0"
    finally:
        client.close()


def test_postgres_accepts_connections() -> None:
    dsn = (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@localhost:{os.environ.get('POSTGRES_HOST_PORT', '5432')}/{os.environ['POSTGRES_DB']}"
    )
    with psycopg.connect(dsn, connect_timeout=3) as conn:
        assert conn.execute("SELECT 1").fetchone() == (1,)


def test_rabbitmq_accepts_connections() -> None:
    url = f"amqp://{os.environ['RABBITMQ_USER']}:{os.environ['RABBITMQ_PASSWORD']}@localhost:5672/"

    async def connect() -> None:
        conn = await aio_pika.connect(url, timeout=3)
        await conn.close()

    asyncio.run(connect())


@pytest.mark.parametrize(("service", "port"), SERVICE_PORTS.items())
def test_service_is_ready(service: str, port: int) -> None:
    response = httpx.get(f"http://localhost:{port}/ready", timeout=5)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
