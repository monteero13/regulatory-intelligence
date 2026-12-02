"""Ingestion persistence and publication against real MongoDB and RabbitMQ.

Run: uv run --env-file .env pytest -m integration tests/integration -v
"""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import aio_pika
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from pymongo import AsyncMongoClient

from ingestion.accounts import AccountDecryptionError, AccountStore
from ingestion.normalize import normalize, to_event
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlPage
from ingestion.publisher import OutboxRelay, declare_exchange
from ingestion.repository import OUTBOX, ChangeRepository

pytestmark = pytest.mark.integration

MONGO_URI = "mongodb://localhost:27017/?directConnection=true"


def _amqp_url() -> str:
    return f"amqp://{os.environ['RABBITMQ_USER']}:{os.environ['RABBITMQ_PASSWORD']}@localhost:5672/"


Mongo = AsyncMongoClient[dict[str, Any]]


@asynccontextmanager
async def _mongo() -> AsyncIterator[tuple[Mongo, str]]:
    client: Mongo = AsyncMongoClient(MONGO_URI)
    db_name = f"ri_test_{uuid4().hex[:8]}"
    try:
        yield client, db_name
    finally:
        await client.drop_database(db_name)
        await client.close()


def _run(test: Callable[[Mongo, str], Awaitable[None]]) -> None:
    async def wrapper() -> None:
        async with _mongo() as (client, db_name):
            await test(client, db_name)

    asyncio.run(wrapper())


def _change(check_id: int = 98765) -> Any:
    page = PageCrawlPage(id=1234, url="https://www.example.gov/energy")
    check = PageCrawlCheck(id=check_id, status="notified", created_at=datetime.now(UTC))
    return normalize("ana", page, check, "-5\n+3", max_diff_chars=1_000)


def test_account_tokens_are_encrypted_at_rest() -> None:
    async def test(client: Mongo, db_name: str) -> None:
        key = SecretStr(Fernet.generate_key().decode())
        store = AccountStore(client[db_name], key)
        await store.upsert("ana", SecretStr("secret-token"), workspace_id=7)

        raw = await client[db_name]["pagecrawl_accounts"].find_one({"_id": "ana"})
        assert raw is not None
        assert "secret-token" not in json.dumps(raw, default=str)

        [account] = await store.list_enabled()
        assert account.token.get_secret_value() == "secret-token"
        assert account.workspace_id == 7

        assert await store.disable("ana")
        assert await store.list_enabled() == []

    _run(test)


def test_wrong_encryption_key_fails_explicitly() -> None:
    async def test(client: Mongo, db_name: str) -> None:
        await AccountStore(client[db_name], SecretStr(Fernet.generate_key().decode())).upsert(
            "ana", SecretStr("secret-token"), None
        )
        other = AccountStore(client[db_name], SecretStr(Fernet.generate_key().decode()))
        with pytest.raises(AccountDecryptionError):
            await other.list_enabled()

    _run(test)


def test_change_and_outbox_written_together_and_duplicates_ignored() -> None:
    async def test(client: Mongo, db_name: str) -> None:
        repo = ChangeRepository(client, db_name)
        await repo.ensure_indexes()
        change = _change()

        assert await repo.save_with_event(change, to_event(change)) is True
        assert await repo.exists(change.change_id)
        # Same change again (new event id, as a re-poll would produce): nothing new is stored.
        assert await repo.save_with_event(change, to_event(change)) is False

        assert await client[db_name]["changes"].count_documents({}) == 1
        assert await client[db_name][OUTBOX].count_documents({}) == 1
        stored = await client[db_name]["changes"].find_one({"_id": str(change.change_id)})
        assert stored is not None
        assert stored["diff"] == "-5\n+3"
        assert stored["source_url"] == "https://www.example.gov/energy"

    _run(test)


def test_relay_publishes_pending_events_once() -> None:
    async def test(client: Mongo, db_name: str) -> None:
        repo = ChangeRepository(client, db_name)
        await repo.ensure_indexes()
        for check_id in (1, 2):
            change = _change(check_id)
            await repo.save_with_event(change, to_event(change))

        connection = await aio_pika.connect(_amqp_url())
        try:
            channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
            # Isolated exchange: publishing to the real `ri.events` would leave test events in
            # the orchestrator's queue of the dev stack.
            exchange = await channel.declare_exchange(
                f"test.events.{uuid4().hex[:8]}", aio_pika.ExchangeType.TOPIC, auto_delete=True
            )
            queue = await channel.declare_queue(exclusive=True, auto_delete=True)
            await queue.bind(exchange, routing_key="change.normalized")

            relay = OutboxRelay(client[db_name], exchange, batch_size=10)
            assert await relay.publish_pending() == 2
            assert await relay.publish_pending() == 0

            bodies = []
            for _ in range(2):
                message = await queue.get(timeout=5)
                await message.ack()
                bodies.append(json.loads(message.body))
            assert [b["payload"]["pagecrawl_check_id"] for b in bodies] == [1, 2]
            assert all(b["event_type"] == "change.normalized" for b in bodies)
        finally:
            await connection.close()

    _run(test)


def test_unroutable_event_stays_in_outbox() -> None:
    async def test(client: Mongo, db_name: str) -> None:
        repo = ChangeRepository(client, db_name)
        change = _change()
        event = to_event(change).model_copy(update={"event_type": f"test.unrouted_{uuid4().hex}"})
        await repo.save_with_event(change, event)

        connection = await aio_pika.connect(_amqp_url())
        try:
            channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
            relay = OutboxRelay(client[db_name], await declare_exchange(channel), batch_size=10)
            with pytest.raises(aio_pika.exceptions.DeliveryError):
                await relay.publish_pending()
        finally:
            await connection.close()
        assert await client[db_name][OUTBOX].count_documents({"published_at": None}) == 1

    _run(test)
