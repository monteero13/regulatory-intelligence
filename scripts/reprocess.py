"""Re-run the workflow for already processed changes (e.g. after changing the department profile).

Finished executions are idempotent (a redelivered event is a DUPLICATE). This tool deletes the
execution's LangGraph checkpoint and marks its outbox event as unpublished, so the ingestion
relay publishes it again and the orchestrator runs it from scratch. History is kept: attempts,
node events and LLM interactions accumulate; only the assessment is replaced.

    uv run --env-file .env python scripts/reprocess.py --account mi-cuenta
    uv run --env-file .env python scripts/reprocess.py --change-id <uuid> [--change-id ...]
"""

import argparse
import asyncio
import os
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pymongo import AsyncMongoClient

from orchestrator.state import execution_id_for


def _postgres_dsn() -> str:
    return (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@localhost:{os.environ.get('POSTGRES_HOST_PORT', '5432')}/{os.environ['POSTGRES_DB']}"
    )


async def main(args: argparse.Namespace) -> None:
    mongo: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(args.mongodb_uri)
    db = mongo[args.database]
    query: dict[str, Any] = (
        {"_id": {"$in": args.change_id}} if args.change_id else {"account_id": args.account}
    )
    change_ids = [doc["_id"] async for doc in db["changes"].find(query, {"_id": 1})]
    async with AsyncPostgresSaver.from_conn_string(_postgres_dsn()) as saver:
        for change_id in change_ids:
            await saver.adelete_thread(execution_id_for(change_id))
            result = await db["outbox"].update_many(
                {"correlation_id": change_id}, {"$set": {"published_at": None}}
            )
            print(f"{change_id}: requeued ({result.modified_count} event)")
    await mongo.close()
    print(f"{len(change_ids)} change(s) will be reprocessed by the running stack")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--account", help="every change of this account")
    target.add_argument("--change-id", action="append", help="a change id (repeatable)")
    parser.add_argument(
        "--mongodb-uri",
        default=os.environ.get(
            "SIMULATE_MONGODB_URI", "mongodb://localhost:27017/?directConnection=true"
        ),
    )
    parser.add_argument("--database", default="ri_business")
    asyncio.run(main(parser.parse_args()))
