# pf — Personal Finance Pipeline

A local-first personal finance pipeline: pull transactions from a bank data provider, transform them into double-entry postings with dbt, render a plain-text [hledger](https://hledger.org/) journal, and visualize everything with a local [Evidence](https://evidence.dev/) dashboard.

The project started on Monarch Money and is **migrating to [Plaid](https://plaid.com/)** as the real transaction source. Both extractors currently run side by side; `fct_transaction_reconciliation` compares their output per institution so the cutover can happen once Plaid's data is verified to match.

## Architecture

```
Monarch Money API   +   Plaid API
        ↓  (Python extract, src/pf/extract/)
raw tables in DuckDB (upserted by id, immutable JSON audit log on disk)
        ↓  (dbt models, dbt/finance/)
fct_hledger_postings              — double-entry postings, DuckDB is the source of truth
fct_transaction_reconciliation    — Monarch ↔ Plaid match/diff, drives the migration
        ↓  (render step, src/pf/render/)
finance.journal  — a real hledger journal (via hledger's own CSV importer)
        ↓
Evidence dashboard (dashboard/) reads DuckDB directly — net worth, cash flow, transactions, ingest QA, reconciliation
```

Key design decisions:
- **DuckDB is the source of truth**, not the journal file. dbt only reads/writes tables, so the transform logic (categorization, account mapping, transfer matching) lives as SQL, and the hledger journal is a *rendered export*, not a hand-edited input.
- **Account mapping is explicit and hand-maintained** (`dbt/finance/seeds/account_mapping.csv`, gitignored — see `.example` files) rather than derived from messy institution display names.
- **Transfers and credit card payments** arrive from Monarch as two separate single-sided transactions; dbt matches them into real two-sided postings (`assets:X ↔ assets:Y`), falling back to a visible placeholder account for genuine unmatched legs — not a shared clearing account.
- **Opening balances** are entered by hand from real bank/card statements (`dbt/finance/seeds/opening_balances.csv`, gitignored), since the aggregator API doesn't expose full historical balance snapshots.

## Stack

- **Extract/CLI**: Python, [`monarchmoneycommunity`](https://github.com/bradleyseanf/monarchmoneycommunity), [Typer](https://typer.tiangolo.com/), [uv](https://docs.astral.sh/uv/)
- **Transform**: [dbt](https://www.getdbt.com/) with the [dbt-duckdb](https://github.com/duckdb/dbt-duckdb) adapter
- **Storage**: [DuckDB](https://duckdb.org/), a single local file
- **Journal**: [hledger](https://hledger.org/) — plain-text double-entry accounting
- **Dashboard**: [Evidence](https://evidence.dev/) — SQL + Markdown, reads DuckDB directly

## Setup

```bash
uv sync

cp dbt/finance/seeds/account_mapping.csv.example dbt/finance/seeds/account_mapping.csv
cp dbt/finance/seeds/opening_balances.csv.example dbt/finance/seeds/opening_balances.csv
# edit both with your real account ids/names/opening balances

cp dbt/finance/profiles.yml.example dbt/finance/profiles.yml
cp .env.example .env
# Create .plaid_credentials.json from .plaid_credentials.json.example when using Plaid.
```

## Usage

```bash
# Pull data from Monarch Money (interactive login, session cached after first run)
uv run pf sync

# Connect Plaid through a local browser window, then sync all linked Items
uv run pf plaid link
uv run pf plaid sync

# Run the dbt transform
cd dbt/finance && uv run --project .. dbt seed && uv run --project .. dbt run

# Render the hledger journal
uv run pf render

# Run the dashboard
cd dashboard && bun install && bun run sources && bun run dev
```

## Plaid migration

Plaid is being brought up as a replacement for Monarch, one institution at a
time. Until an institution's Plaid data is verified against Monarch,
Monarch remains the ledger's real input for that institution; Plaid data is
extracted and stored in parallel so `fct_transaction_reconciliation` can
compare the two per institution before anything cuts over. Copy the
account-registry example to `dbt/finance/seeds/account_registry.csv` and add
one row per source account (both Monarch and Plaid) that belongs to a
canonical account, then `uv run pf reconcile` to see match/mismatch counts.

## Experimental: hledger on a database

An experimental track is exploring backing hledger's journal storage with a database
(Postgres for now) instead of a plain-text file — "Option 3" in
[`docs/ledger/hledger-database-storage.md`](docs/ledger/hledger-database-storage.md), built
via the storage seam designed in
[`docs/ledger/storage-seam-design.md`](docs/ledger/storage-seam-design.md). A working
proof-of-concept that loads a journal from Postgres and checks parse parity lives in
[`experiments/hledger-pg-poc/`](experiments/hledger-pg-poc/) (`docker compose up --build`).
This does not change the current pipeline — DuckDB stays canonical and the journal is still
a rendered export.

## Project layout

```
src/pf/            Python: extract (Monarch → DuckDB), render (DuckDB → hledger journal), CLI
dbt/finance/        dbt project: staging models, marts, seeds (account mapping, opening balances)
dashboard/          Evidence dashboard: accounts, cash flow, transactions
```
