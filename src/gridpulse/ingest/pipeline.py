"""Ingest jobs: fetch -> parse -> validate (contract) -> write one Parquet file per month.

Monthly partitions are rewritten in full each run, so jobs are idempotent and
re-running a backfill never duplicates rows.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

import pandas as pd

from gridpulse.config import get_settings, get_topology
from gridpulse.contracts import EiaRegionSchema, LoadForecastSchema, LoadSchema, WeatherSchema
from gridpulse.ingest import eia, nyiso, openmeteo
from gridpulse.ingest.http import make_client
from gridpulse.storage import Lake
from gridpulse.timeutils import month_starts, next_month, today_market

if TYPE_CHECKING:
    import pandera.pandas as pa

log = logging.getLogger(__name__)


def _write_by_month(
    lake: Lake, df: pd.DataFrame, rel_dir: str, ts_col: str, schema: type[pa.DataFrameModel]
) -> list[str]:
    if df.empty:
        return []
    validated = schema.validate(df)
    month_key = validated[ts_col].dt.strftime("%Y-%m")
    written = []
    for key, part in validated.groupby(month_key):
        written.append(lake.write_parquet(part.sort_values(ts_col), f"{rel_dir}/{key}.parquet"))
    return written


# ------------------------------------------------------------------------- NYISO
def ingest_nyiso(
    dataset: nyiso.Dataset, start: date, end: date, lake: Lake | None = None
) -> list[str]:
    lake = lake or Lake()
    topo = get_topology()
    written: list[str] = []
    with make_client() as client:
        for month in month_starts(start, end):
            files = nyiso.fetch_month(client, dataset, month)
            if not files:
                log.warning("no %s data for %s", dataset, month)
                continue
            out: pd.DataFrame
            if dataset == "palIntegrated":
                df = pd.concat([nyiso.parse_pal_integrated(b, topo) for b in files.values()])
                out = LoadSchema.validate(df.drop_duplicates(["ts_utc", "area", "source"]))
                out = out.sort_values(["ts_utc", "area"])
                rel = f"raw/nyiso/pal_integrated/{month:%Y-%m}.parquet"
            else:
                df = pd.concat([nyiso.parse_isolf(b, d, topo) for d, b in files.items()])
                out = LoadForecastSchema.validate(df).sort_values(["issue_date", "ts_utc", "area"])
                rel = f"raw/nyiso/isolf/{month:%Y-%m}.parquet"  # keyed by issue month
            written.append(lake.write_parquet(out, rel))
            log.info("wrote %s (%d rows)", rel, len(out))
    return written


# ------------------------------------------------------------------------- weather
def ingest_weather(
    vintage: openmeteo.Vintage,
    start: date | None = None,
    end: date | None = None,
    lake: Lake | None = None,
    model: str | None = None,
) -> list[str]:
    lake = lake or Lake()
    stations = get_topology().stations()
    rel_dir = f"raw/weather/{vintage}"
    with make_client() as client:
        if vintage == "forecast":
            df = openmeteo.fetch(client, "forecast", stations, model=model)
            issued = pd.Timestamp.now(tz="UTC").floor("h")
            rel = f"{rel_dir}/issued={issued:%Y-%m-%dT%H}.parquet"
            return [lake.write_parquet(WeatherSchema.validate(df), rel)]

        assert start is not None and end is not None
        written: list[str] = []
        for month in month_starts(start, end):
            # Always fetch the whole month (up to today) so each partition is complete.
            m_end = min(next_month(month) - timedelta(days=1), today_market())
            df = openmeteo.fetch(client, vintage, stations, month, m_end, model=model)
            in_month = df["ts_utc"].dt.strftime("%Y-%m") == f"{month:%Y-%m}"
            written += _write_by_month(lake, df[in_month], rel_dir, "ts_utc", WeatherSchema)
        return written


# ------------------------------------------------------------------------- EIA-930
def ingest_eia(start: date, end: date, lake: Lake | None = None) -> list[str]:
    key = get_settings().eia_api_key
    if key is None:
        raise RuntimeError("GRIDPULSE_EIA_API_KEY is not set (see .env.example)")
    lake = lake or Lake()
    topo = get_topology()
    written: list[str] = []
    with make_client() as client:
        for month in month_starts(start, end):
            s = datetime.combine(month, time(0))
            e = datetime.combine(next_month(month), time(0))  # hour-ending covers month end
            region = eia.fetch_region(client, key.get_secret_value(), topo.bas.keys(), s, e)
            in_month = region["ts_utc"].dt.strftime("%Y-%m") == f"{month:%Y-%m}"
            written += _write_by_month(
                lake, region[in_month], "raw/eia/region", "ts_utc", EiaRegionSchema
            )
            subs = [
                eia.fetch_subregion(client, key.get_secret_value(), ba, s, e, topo)
                for ba in topo.bas
            ]
            sub = pd.concat(subs, ignore_index=True)
            in_month = sub["ts_utc"].dt.strftime("%Y-%m") == f"{month:%Y-%m}"
            written += _write_by_month(
                lake, sub[in_month], "raw/eia/subregion", "ts_utc", LoadSchema
            )
    return written
