import typer

from pf.extract.monarch import run_sync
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


def main() -> None:
    app()
