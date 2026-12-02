"""Everything PageCrawl knows about a change, stored with it (ADR 0016).

Per change: AI summary, priority score, visual difference, before/after text of each tracked
element, Markdown diff and images (before/after side by side, rendered diff card, visual diff)
in artifact storage. Every piece is optional: a failure is recorded, never blocks the change.

Backfill existing changes:  python -m ingestion.enrich
"""

import argparse
import asyncio
import logging
import sys
from typing import Any

from common.storage import ArtifactStore
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlClient, PageCrawlError, PageCrawlPage

logger = logging.getLogger(__name__)

MAX_ELEMENT_CHARS = 20_000
MAX_MARKDOWN_CHARS = 100_000
IMAGES = ("before_after", "diff_card", "visual_diff")
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png"}


async def collect_details(
    client: PageCrawlClient,
    store: ArtifactStore,
    change_id: str,
    page: PageCrawlPage,
    check: PageCrawlCheck,
    previous: PageCrawlCheck | None,
) -> dict[str, Any]:
    errors: list[str] = []
    labels = {e.id: e.label for e in page.elements}
    elements = []
    for key, reading in check.elements.items():
        before = previous.elements.get(key) if previous else None
        elements.append(
            {
                "element_id": reading.element_id,
                "label": labels.get(reading.element_id),
                "changed": bool(reading.changed),
                "difference": reading.difference,
                "before": (before.contents or "")[:MAX_ELEMENT_CHARS] if before else None,
                "after": (reading.contents or "")[:MAX_ELEMENT_CHARS],
            }
        )

    markdown = None
    try:
        markdown = await client.get_diff_markdown(page.id, check.id)
    except PageCrawlError as exc:
        errors.append(f"diff_markdown: {exc}")

    images: dict[str, str | None] = {}
    for kind in IMAGES:
        try:
            image = await client.get_image(kind, page.id, check.id)
        except PageCrawlError as exc:
            errors.append(f"{kind}: {exc}")
            image = None
        if image is None:
            images[kind] = None
            continue
        data, content_type = image
        extension = EXTENSIONS.get(content_type, "bin")
        images[kind] = store.put("pagecrawl", change_id, f"{kind}.{extension}", data)

    return {
        "page_slug": page.slug,
        "app_url": f"https://pagecrawl.io/app/pages/{page.slug}" if page.slug else None,
        "check_status": check.status,
        "priority_score": check.priority_score,
        "visual_diff": check.visual_diff,
        "previous_check_id": previous.id if previous else None,
        "elements": elements,
        "diff_markdown": (markdown or "")[:MAX_MARKDOWN_CHARS] or None,
        "images": images,
        "errors": errors,
    }


async def _backfill(limit: int) -> int:
    import httpx
    from pymongo import AsyncMongoClient

    from ingestion.accounts import AccountStore
    from ingestion.settings import IngestionSettings

    settings = IngestionSettings()
    if settings.artifacts_dir is None:
        print("ARTIFACTS_DIR is not set", file=sys.stderr)
        return 1
    mongo: Any = AsyncMongoClient(settings.mongodb_uri.get_secret_value())
    db = mongo[settings.mongodb_database]
    store = ArtifactStore(settings.artifacts_dir)
    accounts = {
        a.account_id: a
        for a in await AccountStore(db, settings.pagecrawl_token_encryption_key).list_enabled()
    }
    done = 0
    async with httpx.AsyncClient(
        base_url=str(settings.pagecrawl_base_url), timeout=settings.pagecrawl_timeout_seconds
    ) as http:
        cursor = db["changes"].find({"pagecrawl_details": {"$exists": False}}).limit(limit)
        async for change in cursor:
            account = accounts.get(change["account_id"])
            if account is None:
                continue
            client = PageCrawlClient(http, account.token, workspace_id=account.workspace_id)
            history = await client.get_history(change["pagecrawl_page_id"], take=50)
            checks = history.checks  # newest first
            index = next(
                (i for i, c in enumerate(checks) if c.id == change["pagecrawl_check_id"]), None
            )
            if index is None:
                logger.warning(
                    "Check %s no longer in PageCrawl history", change["pagecrawl_check_id"]
                )
                continue
            previous = checks[index + 1] if index + 1 < len(checks) else None
            details = await collect_details(
                client, store, change["_id"], history, checks[index], previous
            )
            await db["changes"].update_one(
                {"_id": change["_id"]}, {"$set": {"pagecrawl_details": details}}
            )
            done += 1
            print(f"enriched {change['_id']} ({len(details['errors'])} error(s))")
    await mongo.close()
    print(f"{done} change(s) enriched")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill PageCrawl details of stored changes")
    parser.add_argument("--limit", type=int, default=500)
    sys.exit(asyncio.run(_backfill(parser.parse_args().limit)))
