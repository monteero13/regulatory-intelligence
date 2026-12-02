"""Read-only checks against the real PageCrawl API (Phase 1 DoD).

Run: uv run --env-file .env pytest -m pagecrawl_live tests/integration -v
Needs PAGECRAWL_API_TOKEN for an account with at least one monitored page.
"""

import asyncio
import os

import httpx
import pytest
from pydantic import SecretStr

from ingestion.normalize import is_change, normalize
from ingestion.pagecrawl import PageCrawlClient

pytestmark = pytest.mark.pagecrawl_live


def test_list_history_and_diff_against_real_api() -> None:
    token = os.environ.get("PAGECRAWL_API_TOKEN", "")
    assert token, "PAGECRAWL_API_TOKEN is empty: set it in .env to run the live test"

    async def run() -> None:
        async with httpx.AsyncClient(base_url=os.environ["PAGECRAWL_BASE_URL"], timeout=30) as http:
            client = PageCrawlClient(http, SecretStr(token))
            pages = await client.list_pages()
            assert pages, "The account has no active monitored pages"

            history = await client.get_history(pages[0].id, take=5)
            assert history.id == pages[0].id
            changes = [c for c in history.checks if is_change(c)]
            if changes:
                diff = await client.get_diff_patch(history.id, changes[0].id)
                change = normalize("live-test", history, changes[0], diff, max_diff_chars=100_000)
                assert change.pagecrawl_check_id == changes[0].id

    asyncio.run(run())
