# pf — Personal Finance Pipeline

A local-first personal finance pipeline: pull transactions from an aggregator (Monarch Money), transform them into double-entry postings with dbt, render a plain-text [hledger](https://hledger.org/) journal, and visualize everything with a local [Evidence](https://evidence.dev/) dashboard.

## Architecture

```
Monarch Money API
        ↓  (Python extract, src/pf/extract/)
raw tables in DuckDB (upserted by id, immutable JSON audit log on disk)
        ↓  (dbt models, dbt/finance/)
fct_hledger_postings  — double-entry postings, DuckDB is the source of truth
        ↓  (render step, src/pf/render/)
finance.journal  — a real hledger journal (via hledger's own CSV importer)
        ↓
Evidence dashboard (dashboard/) reads DuckDB directly — net worth, cash flow, transactions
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
```

## Usage

```bash
# Pull data from Monarch Money (interactive login, session cached after first run)
uv run pf sync

# Run the dbt transform
cd dbt/finance && uv run --project .. dbt seed && uv run --project .. dbt run

# Render the hledger journal
uv run pf render

# Run the dashboard
cd dashboard && bun install && bun run sources && bun run dev
```

## Project layout

```
src/pf/            Python: extract (Monarch → DuckDB), render (DuckDB → hledger journal), CLI
dbt/finance/        dbt project: staging models, marts, seeds (account mapping, opening balances)
dashboard/          Evidence dashboard: accounts, cash flow, transactions
```
