"""Renders fct_hledger_postings (DuckDB) into hledger's CSV + .csv.rules
import format, then invokes `hledger print` to produce a real .journal file.

Why CSV + rules rather than hand-writing journal syntax directly: hledger's
CSV importer supports explicit account1/account2/amount/description/status/
comment fields (verified empirically — see docs/data-model.md and session
history), so both postings we've already resolved in dbt can be handed to
hledger directly rather than us re-implementing journal-line formatting.

account_mapping.csv is the source of truth for account names — see
dbt/finance/seeds/account_mapping.csv and docs/data-model.md.
"""

import csv
import subprocess
from pathlib import Path

import duckdb

from pf.config import load_config

CSV_FIELDS = [
    "date",
    "description",
    "amount",
    "account1",
    "account2",
    "status",
    "comment",
]


def _status_marker(is_pending: bool) -> str:
    # docs/data-model.md: pending transactions are included, tagged distinctly.
    return "!" if is_pending else "*"


def _comment(merchant_name: str | None, notes: str | None) -> str:
    # docs/data-model.md: merchant.name and notes carry through as tags/comment.
    parts = []
    if merchant_name:
        parts.append(f"merchant:{merchant_name}")
    if notes:
        parts.append(f"notes:{notes}")
    return ", ".join(parts)


def export_csv(duckdb_path: str, csv_path: Path) -> int:
    """Reads fct_hledger_postings and writes hledger-importable CSV.
    Returns the number of rows written.
    """
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        unmapped = con.execute(
            "SELECT DISTINCT _unmapped_account_count FROM fct_hledger_postings"
        ).fetchone()
        if unmapped and unmapped[0] > 0:
            raise RuntimeError(
                f"{unmapped[0]} account id(s) have no entry in "
                "dbt/finance/seeds/account_mapping.csv — add them before rendering. "
                "(docs/data-model.md: unmapped accounts fail loudly.)"
            )

        rows = con.execute(
            """
            SELECT
                transaction_date,
                merchant_name,
                notes,
                is_pending,
                account_posting,
                account_amount,
                category_posting,
                category_amount
            FROM fct_hledger_postings
            ORDER BY transaction_date, monarch_transaction_id
            """
        ).fetchall()
    finally:
        con.close()

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_FIELDS)
        for (
            transaction_date,
            merchant_name,
            notes,
            is_pending,
            account_posting,
            account_amount,
            category_posting,
            category_amount,
        ) in rows:
            writer.writerow(
                [
                    transaction_date.isoformat(),
                    merchant_name or "(unknown)",
                    f"{account_amount:.2f}",
                    account_posting,
                    category_posting,
                    _status_marker(is_pending),
                    _comment(merchant_name, notes),
                ]
            )

    return len(rows)


def write_rules_file(rules_path: Path) -> None:
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    rules_path.write_text(
        "skip 1\n"
        "fields " + ", ".join(CSV_FIELDS) + "\n"
    )


def render_journal(csv_path: Path, rules_path: Path, journal_path: Path) -> None:
    """Runs `hledger print` against the CSV+rules to materialize a real
    .journal text file."""
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            "hledger",
            "-f",
            str(csv_path),
            "--rules-file",
            str(rules_path),
            "print",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"hledger print failed:\n{result.stderr}")
    journal_path.write_text(result.stdout)


def run_render() -> None:
    config = load_config()
    journal_dir = config.duckdb_path.parent.parent / "journal"
    csv_path = journal_dir / "transactions.csv"
    rules_path = journal_dir / "transactions.csv.rules"
    journal_path = journal_dir / "finance.journal"

    n = export_csv(str(config.duckdb_path), csv_path)
    print(f"Exported {n} postings to {csv_path}")

    write_rules_file(rules_path)
    print(f"Wrote rules file to {rules_path}")

    render_journal(csv_path, rules_path, journal_path)
    print(f"Rendered journal to {journal_path}")
