"""Readiness checks for infrastructure dependencies.

Drivers are optional extras (`common[mongo]`, `common[postgres]`, `common[rabbitmq]`) and are
imported lazily so each service only installs what it uses.
"""

import os
from pathlib import Path

from pydantic import SecretStr

from common.app import ReadinessCheck

# ponytail: each check opens a short-lived connection; switch to pinging the service's
# long-lived client once services hold one (Phase 1+).


def mongo_check(uri: SecretStr) -> ReadinessCheck:
    async def check() -> None:
        from pymongo import AsyncMongoClient

        client: AsyncMongoClient[dict[str, object]] = AsyncMongoClient(
            uri.get_secret_value(), serverSelectionTimeoutMS=2000
        )
        try:
            await client.admin.command("ping")
        finally:
            await client.close()

    return check


def postgres_check(dsn: SecretStr) -> ReadinessCheck:
    async def check() -> None:
        import psycopg

        conn = await psycopg.AsyncConnection.connect(dsn.get_secret_value(), connect_timeout=2)
        await conn.close()

    return check


def rabbitmq_check(url: SecretStr) -> ReadinessCheck:
    async def check() -> None:
        import aio_pika

        conn = await aio_pika.connect(url.get_secret_value(), timeout=2)
        await conn.close()

    return check


def writable_dir_check(path: Path) -> ReadinessCheck:
    async def check() -> None:
        # Local stat on a mounted volume: negligible blocking.
        if not path.is_dir() or not os.access(path, os.W_OK):  # noqa: ASYNC240
            raise PermissionError(f"Artifact directory not writable: {path}")

    return check
