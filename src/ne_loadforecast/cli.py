"""`ne-loadforecast` command line, e.g. `uv run ne-loadforecast ingest eia --start 2025-01-01`."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Annotated

import typer

from ne_loadforecast.config import get_topology
from ne_loadforecast.ingest import pipeline
from ne_loadforecast.timeutils import today_market

app = typer.Typer(no_args_is_help=True, add_completion=False)
ingest = typer.Typer(no_args_is_help=True, help="Fetch source data into the lake.")
app.add_typer(ingest, name="ingest")

Start = Annotated[date | None, typer.Option(formats=["%Y-%m-%d"], help="Default: 7 days ago")]
End = Annotated[date | None, typer.Option(formats=["%Y-%m-%d"], help="Default: today (ET)")]


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or today_market()
    return start or end - timedelta(days=7), end


def _report(paths: list[str]) -> None:
    typer.echo(f"wrote {len(paths)} partition(s)")
    for p in paths:
        typer.echo(f"  {p}")


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


@app.command()
def zones() -> None:
    """Print the configured area hierarchy."""
    for code, ba in get_topology().bas.items():
        typer.echo(f"{code}  {ba.name}")
        for z in ba.zones:
            names = ", ".join(s.id for s in z.stations)
            typer.echo(f"  {z.id:<10} {z.name:<34} eia={z.eia_subba:<5} stations: {names}")


@app.command()
def quality(
    out: Annotated[str, typer.Option(help="Markdown report path")] = "docs/data_quality.md",
) -> None:
    """Coverage, gaps and cross-source consistency of the raw lake."""
    from pathlib import Path

    from ne_loadforecast.quality import build_report

    report = build_report()
    Path(out).write_text(report, encoding="utf-8")
    typer.echo(report)


@ingest.command("nyiso-load")
def nyiso_load(start: Start = None, end: End = None) -> None:
    """NYISO zonal actual load (palIntegrated)."""
    _report(pipeline.ingest_nyiso("palIntegrated", *_range(start, end)))


@ingest.command("nyiso-forecast")
def nyiso_forecast(start: Start = None, end: End = None) -> None:
    """NYISO official zonal load forecast (isolf), the benchmark."""
    _report(pipeline.ingest_nyiso("isolf", *_range(start, end)))


@ingest.command()
def weather(
    vintage: Annotated[str, typer.Option(help="observed | day_ahead | forecast")] = "day_ahead",
    start: Start = None,
    end: End = None,
    model: Annotated[str | None, typer.Option(help="Open-Meteo model, e.g. gfs_seamless")] = None,
    pause: Annotated[float, typer.Option(help="Seconds between requests (rate limit)")] = 1.0,
) -> None:
    """Open-Meteo weather for every configured station."""
    if vintage not in ("observed", "day_ahead", "forecast"):
        raise typer.BadParameter("vintage must be observed, day_ahead or forecast")
    s, e = _range(start, end)
    _report(pipeline.ingest_weather(vintage, s, e, model=model, pause_s=pause))  # type: ignore[arg-type]


@ingest.command("eia")
def eia_cmd(start: Start = None, end: End = None) -> None:
    """EIA-930 BA demand + day-ahead forecast, and zonal (subregion) demand."""
    _report(pipeline.ingest_eia(*_range(start, end)))


if __name__ == "__main__":
    app()
