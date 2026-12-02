"""Inject a detected change exactly as ingestion would store it (change + outbox event).

The ingestion relay then publishes `change.normalized` and the real pipeline runs:
orchestrator -> knowledge -> LLM -> browser/Playwright -> documents/PDF MCP agent.
Useful to test end to end without PageCrawl (which cannot see the local fixture site).

    uv run --env-file .env python scripts/simulate_change.py \
        --url http://fixture-site/index.html \
        --removed "View amendment details (draft)" --added "View amendment details"

Prints the change_id and the trace URL.
"""

import argparse
import asyncio
import os
import secrets
from datetime import UTC, datetime
from typing import Any

from pymongo import AsyncMongoClient

from ingestion.normalize import normalize, to_event
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlPage
from ingestion.repository import ChangeRepository


def _patch(removed: list[str], added: list[str]) -> str:
    lines = ["@@ -1 +1 @@", *(f"-{r}" for r in removed), *(f"+{a}" for a in added)]
    return "\n".join(lines) + "\n"


async def main(args: argparse.Namespace) -> None:
    client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(args.mongodb_uri)
    try:
        page = PageCrawlPage(
            id=10**8 + secrets.randbelow(9 * 10**8), url=args.url, name="simulated"
        )
        check = PageCrawlCheck(
            id=10**8 + secrets.randbelow(9 * 10**8),
            status="notified",
            created_at=datetime.now(UTC),
            ai_summary=args.summary,
        )
        change = normalize(
            args.account, page, check, _patch(args.removed, args.added), max_diff_chars=100_000
        )
        repository = ChangeRepository(client, args.database)
        await repository.ensure_indexes()
        await repository.save_with_event(change, to_event(change))
    finally:
        await client.close()
    print(f"change_id: {change.change_id}")
    print(f"trace:     http://localhost:8002/v1/traces/{change.change_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--url", required=True, help="page where the change was detected")
    parser.add_argument("--removed", action="append", default=[], help="removed text (repeatable)")
    parser.add_argument("--added", action="append", default=[], help="added text (repeatable)")
    parser.add_argument("--summary", default=None, help="monitoring summary (optional)")
    parser.add_argument("--account", default="simulated-account")
    parser.add_argument(
        "--mongodb-uri",
        default=os.environ.get(
            "SIMULATE_MONGODB_URI", "mongodb://localhost:27017/?directConnection=true"
        ),
    )
    parser.add_argument("--database", default="ri_business")
    asyncio.run(main(parser.parse_args()))
