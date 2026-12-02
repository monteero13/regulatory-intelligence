"""PageCrawl accounts (analyst = account, ADR 0006) with Fernet-encrypted API tokens.

CLI:
    python -m ingestion.accounts generate-key
    python -m ingestion.accounts add <account_id> [--workspace-id N]  # token from stdin/prompt
    python -m ingestion.accounts disable <account_id>
    python -m ingestion.accounts list
"""

import argparse
import asyncio
import getpass
import sys
from datetime import UTC, datetime
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

COLLECTION = "pagecrawl_accounts"


class AccountDecryptionError(Exception):
    pass


class PageCrawlAccount(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_id: str = Field(min_length=1, max_length=128)
    token: SecretStr
    workspace_id: int | None = None


class AccountStore:
    def __init__(self, db: AsyncDatabase[dict[str, Any]], key: SecretStr) -> None:
        self._accounts = db[COLLECTION]
        self._fernet = Fernet(key.get_secret_value().encode())

    async def upsert(self, account_id: str, token: SecretStr, workspace_id: int | None) -> None:
        encrypted = self._fernet.encrypt(token.get_secret_value().encode()).decode()
        await self._accounts.update_one(
            {"_id": account_id},
            {
                "$set": {
                    "token_encrypted": encrypted,
                    "workspace_id": workspace_id,
                    "enabled": True,
                    "updated_at": datetime.now(UTC),
                }
            },
            upsert=True,
        )

    async def disable(self, account_id: str) -> bool:
        result = await self._accounts.update_one(
            {"_id": account_id}, {"$set": {"enabled": False, "updated_at": datetime.now(UTC)}}
        )
        return result.matched_count == 1

    async def list_enabled(self) -> list[PageCrawlAccount]:
        return [self._decode(doc) async for doc in self._accounts.find({"enabled": True})]

    async def list_ids(self) -> list[tuple[str, bool]]:
        return [
            (doc["_id"], doc["enabled"]) async for doc in self._accounts.find({}, {"enabled": 1})
        ]

    def _decode(self, doc: dict[str, Any]) -> PageCrawlAccount:
        try:
            token = self._fernet.decrypt(doc["token_encrypted"].encode()).decode()
        except InvalidToken as exc:
            raise AccountDecryptionError(
                f"Cannot decrypt token of account {doc['_id']}: "
                "wrong PAGECRAWL_TOKEN_ENCRYPTION_KEY?"
            ) from exc
        return PageCrawlAccount(
            account_id=doc["_id"], token=SecretStr(token), workspace_id=doc.get("workspace_id")
        )


async def _run_cli(args: argparse.Namespace) -> int:
    from ingestion.settings import IngestionSettings

    settings = IngestionSettings()
    client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
        settings.mongodb_uri.get_secret_value()
    )
    try:
        store = AccountStore(
            client[settings.mongodb_database], settings.pagecrawl_token_encryption_key
        )
        if args.command == "add":
            token = (
                sys.stdin.readline().strip()
                if not sys.stdin.isatty()
                else getpass.getpass("Token: ")
            )
            if not token:
                print("Empty token", file=sys.stderr)
                return 1
            await store.upsert(args.account_id, SecretStr(token), args.workspace_id)
            print(f"Account {args.account_id} saved")
        elif args.command == "disable":
            found = await store.disable(args.account_id)
            print(f"Account {args.account_id} disabled" if found else "Account not found")
            return 0 if found else 1
        else:
            for account_id, enabled in await store.list_ids():
                print(f"{account_id}\t{'enabled' if enabled else 'disabled'}")
        return 0
    finally:
        await client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ingestion.accounts")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate-key", help="print a new Fernet key")
    add = sub.add_parser("add", help="create or update an account; token read from stdin")
    add.add_argument("account_id")
    add.add_argument("--workspace-id", type=int, default=None)
    sub.add_parser("disable").add_argument("account_id")
    sub.add_parser("list")
    args = parser.parse_args(argv)

    if args.command == "generate-key":
        print(Fernet.generate_key().decode())
        return 0
    return asyncio.run(_run_cli(args))


if __name__ == "__main__":
    sys.exit(main())
