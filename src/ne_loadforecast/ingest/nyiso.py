"""NYISO public MIS CSVs (no account needed).

Datasets
- ``palIntegrated``: hourly integrated actual load per zone. ``Time Stamp`` is the
  *start* of the hour in local prevailing time; the ``Time Zone`` column (EST/EDT)
  resolves the DST fall-back hour.
- ``isolf``: NYISO's official load forecast, wide format (one column per zone plus a
  ``NYISO`` total). The file for day D is issued on D and covers D..D+5. Local time,
  no timezone column; on the fall-back day the 01:00 row appears twice.

Archive: past months are served as one zip per month (``YYYYMM01<ds>_csv.zip``),
and the current month as daily files (``YYYYMMDD<ds>.csv``).
"""

from __future__ import annotations

import io
import logging
import zipfile
from datetime import date, datetime
from typing import Literal

import httpx
import pandas as pd

from ne_loadforecast.config import Topology
from ne_loadforecast.ingest.http import get
from ne_loadforecast.timeutils import MARKET_TZ, days, month_start, next_month, today_market

log = logging.getLogger(__name__)

BASE_URL = "https://mis.nyiso.com/public/csv"
Dataset = Literal["palIntegrated", "isolf"]
_UTC_OFFSET_H = {"EST": 5, "EDT": 4}


# --------------------------------------------------------------------------- fetch
def fetch_month(client: httpx.Client, dataset: Dataset, month: date) -> dict[date, bytes]:
    """All daily CSVs available for `month`, keyed by file date."""
    month = month_start(month)
    if month < month_start(today_market()):
        url = f"{BASE_URL}/{dataset}/{month:%Y%m%d}{dataset}_csv.zip"
        try:
            payload = get(client, url).content
            return _unzip(payload, dataset)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            log.info("no monthly zip for %s %s, falling back to daily files", dataset, month)

    last_day = min(next_month(month).toordinal() - 1, today_market().toordinal())
    out: dict[date, bytes] = {}
    for d in days(month, date.fromordinal(last_day)):
        try:
            out[d] = get(client, f"{BASE_URL}/{dataset}/{d:%Y%m%d}{dataset}.csv").content
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            log.info("missing %s file for %s", dataset, d)
    return out


def _unzip(payload: bytes, dataset: Dataset) -> dict[date, bytes]:
    out: dict[date, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        for name in zf.namelist():
            if name.endswith(f"{dataset}.csv"):
                out[datetime.strptime(name[:8], "%Y%m%d").date()] = zf.read(name)
    return out


# --------------------------------------------------------------------------- parse
def parse_pal_integrated(csv: bytes, topology: Topology) -> pd.DataFrame:
    """-> ts_utc, ba, area, load_mw, source."""
    df = pd.read_csv(io.BytesIO(csv))
    local = pd.to_datetime(df["Time Stamp"], format="%m/%d/%Y %H:%M:%S")
    offset_h = df["Time Zone"].map(_UTC_OFFSET_H)
    if offset_h.isna().any():
        raise ValueError(f"unexpected Time Zone values: {set(df['Time Zone'].unique())}")
    ts_utc = (local + pd.to_timedelta(offset_h, unit="h")).dt.tz_localize("UTC")

    name_to_area = topology.nyiso_name_to_area()
    area = df["Name"].map(name_to_area)
    unknown = set(df.loc[area.isna(), "Name"].unique())
    if unknown:
        log.warning("dropping unknown NYISO zones: %s", unknown)

    out = pd.DataFrame(
        {
            "ts_utc": ts_utc,
            "ba": "NYIS",
            "area": area,
            "load_mw": pd.to_numeric(df["Integrated Load"], errors="coerce").astype(float),
            "source": "nyiso.palIntegrated",
        }
    )
    return out.dropna(subset=["area"]).reset_index(drop=True)


def parse_isolf(csv: bytes, issue_date: date, topology: Topology) -> pd.DataFrame:
    """-> issue_date, ts_utc, ba, area, forecast_mw, source (long format)."""
    df = pd.read_csv(io.BytesIO(csv))
    local = pd.to_datetime(df["Time Stamp"], format="%m/%d/%Y %H:%M")
    # Rows are in time order, so the repeated fall-back hour can be inferred (EDT, then EST).
    ts = local.dt.tz_localize(MARKET_TZ, ambiguous="infer", nonexistent="NaT").dt.tz_convert("UTC")
    df = df.drop(columns=["Time Stamp"]).assign(ts_utc=ts).dropna(subset=["ts_utc"])

    name_to_area = topology.nyiso_name_to_area()
    long = df.melt(id_vars="ts_utc", var_name="col", value_name="forecast_mw")
    long["area"] = long["col"].str.upper().map(name_to_area)
    unknown = set(long.loc[long["area"].isna(), "col"].unique())
    if unknown:
        log.warning("dropping unknown isolf columns: %s", unknown)

    long = long.dropna(subset=["area"])
    return pd.DataFrame(
        {
            "issue_date": pd.Timestamp(issue_date),
            "ts_utc": long["ts_utc"],
            "ba": "NYIS",
            "area": long["area"],
            "forecast_mw": pd.to_numeric(long["forecast_mw"], errors="coerce").astype(float),
            "source": "nyiso.isolf",
        }
    ).reset_index(drop=True)
