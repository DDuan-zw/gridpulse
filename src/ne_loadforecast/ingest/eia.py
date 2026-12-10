"""EIA-930 hourly grid data via EIA API v2 (free key required).

Routes
- ``electricity/rto/region-data``: BA-level series by ``type``:
  ``D`` demand, ``DF`` day-ahead demand forecast, ``NG`` net generation, ``TI`` interchange.
- ``electricity/rto/region-sub-ba-data``: demand by subregion (load zone), 2018-07+.

Timing: EIA-930 hourly values are reported in *hour-ending* form, so
``ts_utc = period - 1h``. This is cross-checked against NYISO palIntegrated in
tests/integration (the shift that minimises the difference must be 0).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import httpx
import pandas as pd

from ne_loadforecast.config import Topology
from ne_loadforecast.ingest.http import get

log = logging.getLogger(__name__)

BASE_URL = "https://api.eia.gov/v2/electricity/rto"
PAGE_SIZE = 5000


def _paged(client: httpx.Client, route: str, params: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = [*params, ("offset", offset), ("length", PAGE_SIZE)]
        body = get(client, f"{BASE_URL}/{route}/data/", params=page).json()
        if "error" in body:
            raise RuntimeError(f"EIA API error: {body['error']}")
        resp = body["response"]
        data = resp.get("data", [])
        rows.extend(data)
        total = int(resp.get("total", 0))
        offset += len(data)
        if not data or offset >= total:
            return rows


def _base_params(api_key: str, start: datetime, end: datetime) -> list[tuple[str, Any]]:
    return [
        ("api_key", api_key),
        ("frequency", "hourly"),  # UTC periods
        ("data[0]", "value"),
        ("start", start.strftime("%Y-%m-%dT%H")),
        ("end", end.strftime("%Y-%m-%dT%H")),
        ("sort[0][column]", "period"),
        ("sort[0][direction]", "asc"),
    ]


def _period_to_ts_utc(period: pd.Series) -> pd.Series:
    hour_ending = pd.to_datetime(period, format="%Y-%m-%dT%H", utc=True)
    return hour_ending - pd.Timedelta(hours=1)


def fetch_region(
    client: httpx.Client,
    api_key: str,
    respondents: Iterable[str],
    start: datetime,
    end: datetime,
    types: Iterable[str] = ("D", "DF"),
) -> pd.DataFrame:
    """-> ts_utc, ba, type, value_mw, source."""
    params = _base_params(api_key, start, end)
    params += [("facets[respondent][]", r) for r in respondents]
    params += [("facets[type][]", t) for t in types]
    return parse_region(_paged(client, "region-data", params))


def parse_region(rows: list[dict[str, Any]]) -> pd.DataFrame:
    cols = ["ts_utc", "ba", "type", "value_mw", "source"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows)
    return pd.DataFrame(
        {
            "ts_utc": _period_to_ts_utc(df["period"]),
            "ba": df["respondent"],
            "type": df["type"],
            "value_mw": pd.to_numeric(df["value"], errors="coerce").astype(float),
            "source": "eia930.region",
        }
    )[cols]


def fetch_subregion(
    client: httpx.Client,
    api_key: str,
    parent: str,
    start: datetime,
    end: datetime,
    topology: Topology,
) -> pd.DataFrame:
    """-> ts_utc, ba, area, load_mw, source."""
    params = [*_base_params(api_key, start, end), ("facets[parent][]", parent)]
    return parse_subregion(_paged(client, "region-sub-ba-data", params), parent, topology)


def parse_subregion(rows: list[dict[str, Any]], parent: str, topology: Topology) -> pd.DataFrame:
    cols = ["ts_utc", "ba", "area", "load_mw", "source"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows)
    area = df["subba"].astype(str).map(topology.eia_subba_to_area(parent))
    unknown = set(df.loc[area.isna(), "subba"].unique())
    if unknown:
        log.warning("dropping unmapped EIA subregions for %s: %s", parent, unknown)
    out = pd.DataFrame(
        {
            "ts_utc": _period_to_ts_utc(df["period"]),
            "ba": parent,
            "area": area,
            "load_mw": pd.to_numeric(df["value"], errors="coerce").astype(float),
            "source": "eia930.subregion",
        }
    )[cols]
    return out.dropna(subset=["area"]).reset_index(drop=True)
