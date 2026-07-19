import duckdb
import typer

from pf.extract.monarch import run_sync
from pf.extract.plaid import run_link as run_plaid_link
from pf.extract.plaid import run_sync as run_plaid_sync
from pf.config import load_config
from pf.render.hledger import run_render

app = typer.Typer()


@app.command()
def sync() -> None:
    """Pull accounts + transactions from Monarch Money into DuckDB (raw tables)."""
    run_sync()


@app.command()
def render() -> None:
    """Render fct_hledger_postings (built by dbt) into a real .journal file."""
    run_render()


plaid_app = typer.Typer()
app.add_typer(plaid_app, name="plaid")


@plaid_app.command("link")
def plaid_link() -> None:
    """Open a local browser flow to connect a Plaid Item."""
    run_plaid_link()


@plaid_app.command("sync")
def plaid_sync() -> None:
    """Synchronize all linked Plaid Items into raw DuckDB tables."""
    run_plaid_sync()


@app.command()
def reconcile() -> None:
    """Print the current Plaid/Monarch reconciliation summary."""
    con = duckdb.connect(str(load_config().duckdb_path), read_only=True)
    try:
        rows = con.execute("""
            select reconciliation_status, count(*)
            from fct_transaction_reconciliation
            group by reconciliation_status
            order by reconciliation_status
        """).fetchall()
    except duckdb.CatalogException as exc:
        raise typer.BadParameter("Run dbt seed and dbt run first") from exc
    finally:
        con.close()
    for status, count in rows:
        print(f"{status}: {count}")


def main() -> None:
    app()
