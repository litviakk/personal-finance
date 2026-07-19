"""Extract raw data from Monarch Money via monarchmoneycommunity.

Field-level schema for everything this pulls: docs/monarch/monarch-schema.md
Account-mapping/transform contract (what happens to this data next): docs/data-model.md

v1 scope: accounts + transactions + categories. Interactive login with session
caching, so MFA is only prompted once per session lifetime (see monarch-overview.md).

Two-stage persistence:
  1. Dump: every sync writes the raw API response to a timestamped JSON file
     under data/raw/monarch/ — an immutable audit log of exactly what Monarch
     returned, independent of the database.
  2. Merge: upsert each record into DuckDB by its Monarch `id` — one current
     row per id, updated in place on re-sync (not append-only snapshots, not
     delete+reload). This is what dbt staging models read from.
"""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb
from monarchmoney import MonarchMoney

from pf.config import load_config


async def get_client() -> MonarchMoney:
    """Returns an authenticated MonarchMoney client.

    Uses interactive_login(), which prompts for email/password/MFA on the
    terminal and caches the session to disk — subsequent runs reuse the
    cached session until it expires, per monarch-overview.md's "Session
    Persistence" notes.
    """
    config = load_config()
    config.monarch_session_file.parent.mkdir(parents=True, exist_ok=True)

    mm = MonarchMoney(session_file=str(config.monarch_session_file))
    await mm.interactive_login()
    return mm


async def extract_accounts(mm: MonarchMoney) -> list[dict]:
    """Raw account records, per the Account schema in monarch-schema.md."""
    response = await mm.get_accounts()
    return response["accounts"]


async def extract_categories(mm: MonarchMoney) -> list[dict]:
    """Raw category records, including category.group — needed because the
    transactions-list query only returns category {id, name}, not group.
    See monarch-schema.md's Category entity (CategoryFields fragment).
    """
    response = await mm.get_transaction_categories()
    return response["categories"]


async def extract_balance_snapshots(mm: MonarchMoney, account_ids: list[str]) -> list[dict]:
    """Historical daily balance snapshots per account, via get_account_history().
    One API call per account_id (no bulk endpoint). Used to compute opening
    balances for a fixed journal start date — see docs/data-model.md.
    Each returned dict already includes accountId/accountName (added by the
    library itself, see monarchmoney.py get_account_history()).
    """
    snapshots: list[dict] = []
    for account_id in account_ids:
        account_snapshots = await mm.get_account_history(int(account_id))
        snapshots.extend(account_snapshots)
    return snapshots


async def extract_transactions(
    mm: MonarchMoney,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """Raw transaction records, per the Transaction schema in monarch-schema.md.

    Pulls all pages. hidden_from_reports is left at Monarch's default (excludes
    hidden transactions), matching the v1 scope in data-model.md.
    """
    transactions: list[dict] = []
    offset = 0
    limit = 100

    while True:
        response = await mm.get_transactions(
            limit=limit,
            offset=offset,
            start_date=start_date,
            end_date=end_date,
        )
        results = response["allTransactions"]["results"]
        transactions.extend(results)
        if len(results) < limit:
            break
        offset += limit

    return transactions


def dump_raw_json(records: list[dict], entity: str, raw_dir: Path) -> Path:
    """Writes a timestamped JSON file with the raw API response for one
    entity (accounts/transactions/categories). Immutable audit log — never
    overwritten or deleted by later syncs.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = raw_dir / f"{entity}_{ts}.json"
    path.write_text(json.dumps(records, indent=2, default=str))
    return path


def _ensure_tables(con: duckdb.DuckDBPyConnection) -> None:
    for entity in ("accounts", "transactions", "categories"):
        con.execute(
            f"""
            CREATE TABLE IF NOT EXISTS raw_monarch_{entity} (
                id VARCHAR PRIMARY KEY,
                first_synced_at TIMESTAMP,
                last_synced_at TIMESTAMP,
                data JSON
            )
            """
        )
    # Balance snapshots have no independent `id` field from Monarch — each
    # record is keyed by (accountId, date) instead.
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS raw_monarch_balance_snapshots (
            account_id VARCHAR,
            snapshot_date DATE,
            first_synced_at TIMESTAMP,
            last_synced_at TIMESTAMP,
            data JSON,
            PRIMARY KEY (account_id, snapshot_date)
        )
        """
    )
    # Keep the dbt Plaid sources present even before the first Plaid link.
    # The Plaid extractor owns the same schemas and will populate them later.
    con.execute("""
        CREATE TABLE IF NOT EXISTS raw_plaid_items (
            item_id VARCHAR PRIMARY KEY, environment VARCHAR, institution_name VARCHAR,
            cursor VARCHAR, last_synced_at TIMESTAMP, data JSON
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS raw_plaid_accounts (
            account_id VARCHAR PRIMARY KEY, item_id VARCHAR, first_synced_at TIMESTAMP,
            last_synced_at TIMESTAMP, data JSON
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS raw_plaid_transactions (
            transaction_id VARCHAR PRIMARY KEY, item_id VARCHAR, account_id VARCHAR,
            first_synced_at TIMESTAMP, last_synced_at TIMESTAMP, data JSON
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS raw_plaid_transaction_removals (
            transaction_id VARCHAR PRIMARY KEY, item_id VARCHAR, removed_at TIMESTAMP
        )
    """)


def _upsert(
    con: duckdb.DuckDBPyConnection,
    table: str,
    records: list[dict],
) -> None:
    """Upserts records by id: updates data + last_synced_at if the id already
    exists, inserts a new row (with first_synced_at = last_synced_at = now)
    otherwise. One current row per id — no history accumulation, no
    delete+reload.
    """
    if not records:
        return

    con.executemany(
        f"""
        INSERT INTO {table} (id, first_synced_at, last_synced_at, data)
        VALUES (?, now(), now(), ?)
        ON CONFLICT (id) DO UPDATE SET
            last_synced_at = now(),
            data = excluded.data
        """,
        [(r["id"], r) for r in records],
    )


def _upsert_snapshots(con: duckdb.DuckDBPyConnection, snapshots: list[dict]) -> None:
    """Upserts balance snapshots by (account_id, date) — see _ensure_tables."""
    if not snapshots:
        return

    con.executemany(
        """
        INSERT INTO raw_monarch_balance_snapshots
            (account_id, snapshot_date, first_synced_at, last_synced_at, data)
        VALUES (?, ?, now(), now(), ?)
        ON CONFLICT (account_id, snapshot_date) DO UPDATE SET
            last_synced_at = now(),
            data = excluded.data
        """,
        [(s["accountId"], s["date"], s) for s in snapshots],
    )


def merge_into_duckdb(
    accounts: list[dict],
    transactions: list[dict],
    categories: list[dict],
    balance_snapshots: list[dict],
    duckdb_path: str,
) -> None:
    """Upserts raw Monarch records into DuckDB by id. dbt staging models
    (docs/plan.md step 4) are responsible for flattening `data` into typed
    columns from here.
    """
    con = duckdb.connect(duckdb_path)
    try:
        _ensure_tables(con)
        _upsert(con, "raw_monarch_accounts", accounts)
        _upsert(con, "raw_monarch_transactions", transactions)
        _upsert(con, "raw_monarch_categories", categories)
        _upsert_snapshots(con, balance_snapshots)
    finally:
        con.close()


async def sync() -> None:
    """Full extract: login, pull accounts + categories + transactions,
    dump raw JSON to disk, then upsert into DuckDB.
    """
    config = load_config()
    raw_dir = config.duckdb_path.parent / "raw" / "monarch"
    mm = await get_client()

    print("Fetching accounts...")
    accounts = await extract_accounts(mm)
    print(f"  {len(accounts)} accounts")
    dump_raw_json(accounts, "accounts", raw_dir)

    print("Fetching categories...")
    categories = await extract_categories(mm)
    print(f"  {len(categories)} categories")
    dump_raw_json(categories, "categories", raw_dir)

    print("Fetching transactions...")
    transactions = await extract_transactions(mm)
    print(f"  {len(transactions)} transactions")
    dump_raw_json(transactions, "transactions", raw_dir)

    print("Fetching balance snapshots...")
    account_ids = [a["id"] for a in accounts]
    balance_snapshots = await extract_balance_snapshots(mm, account_ids)
    print(f"  {len(balance_snapshots)} snapshots across {len(account_ids)} accounts")
    dump_raw_json(balance_snapshots, "balance_snapshots", raw_dir)

    config.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    merge_into_duckdb(accounts, transactions, categories, balance_snapshots, str(config.duckdb_path))
    print(f"Merged into {config.duckdb_path}")


def run_sync() -> None:
    asyncio.run(sync())
