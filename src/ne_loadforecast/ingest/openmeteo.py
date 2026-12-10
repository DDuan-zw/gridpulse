"""Open-Meteo weather (no key; free for non-commercial use).

Three *vintages*, the core of leakage-safe training:
- ``observed``  Historical Weather API (ERA5 reanalysis). What actually happened.
  Used for long-history ablations only.
- ``day_ahead`` Previous Runs API, ``<var>_previous_day1``: the forecast made about
  one day earlier. This matches the information available when a day-ahead load
  forecast is issued, so it is the **training** input for production models.
- ``forecast``  Forecast API. Live inference input.

Time alignment: instantaneous variables (temperature, ...) are valid at the stamp.
``shortwave_radiation`` is the mean over the *preceding* hour, so it is shifted back
one hour to align with our interval-start convention (``ts_utc``).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any, Literal

import httpx
import pandas as pd

from ne_loadforecast.config import Station
from ne_loadforecast.ingest.http import get

log = logging.getLogger(__name__)

Vintage = Literal["observed", "day_ahead", "forecast"]

ENDPOINTS: dict[Vintage, str] = {
    "observed": "https://archive-api.open-meteo.com/v1/archive",
    "day_ahead": "https://previous-runs-api.open-meteo.com/v1/forecast",
    "forecast": "https://api.open-meteo.com/v1/forecast",
}

# Open-Meteo variable -> our column name
VARIABLES: dict[str, str] = {
    "temperature_2m": "temp_f",
    "dew_point_2m": "dewpoint_f",
    "relative_humidity_2m": "rh_pct",
    "wind_speed_10m": "wind_mph",
    "cloud_cover": "cloud_pct",
    "shortwave_radiation": "ghi_wm2",
}
PREVIOUS_DAY_SUFFIX = "_previous_day1"
WEATHER_COLUMNS = list(VARIABLES.values())

StationRef = tuple[str, Station]  # (zone id, station)


def fetch(
    client: httpx.Client,
    vintage: Vintage,
    stations: Sequence[StationRef],
    start: date | None = None,
    end: date | None = None,
    *,
    forecast_days: int = 3,
    model: str | None = None,
    stations_per_request: int = 10,
    pause_s: float = 1.0,
) -> pd.DataFrame:
    """Hourly weather for many stations -> ts_utc, zone, station, vintage, <vars>."""
    if vintage != "forecast" and (start is None or end is None):
        raise ValueError("start and end are required for historical vintages")

    frames: list[pd.DataFrame] = []
    for i in range(0, len(stations), stations_per_request):
        batch = stations[i : i + stations_per_request]
        params = _params(vintage, batch, start, end, forecast_days, model)
        payload = get(client, ENDPOINTS[vintage], params=params).json()
        results = payload if isinstance(payload, list) else [payload]
        if len(results) != len(batch):
            raise ValueError(f"expected {len(batch)} locations, got {len(results)}")
        frames.extend(
            _parse_one(r, zone, st, vintage) for r, (zone, st) in zip(results, batch, strict=True)
        )
        if pause_s:
            time.sleep(pause_s)  # be polite to a free API
    return pd.concat(frames, ignore_index=True)


def _params(
    vintage: Vintage,
    batch: Sequence[StationRef],
    start: date | None,
    end: date | None,
    forecast_days: int,
    model: str | None,
) -> dict[str, Any]:
    suffix = PREVIOUS_DAY_SUFFIX if vintage == "day_ahead" else ""
    params: dict[str, Any] = {
        "latitude": ",".join(f"{s.lat:.4f}" for _, s in batch),
        "longitude": ",".join(f"{s.lon:.4f}" for _, s in batch),
        "hourly": ",".join(v + suffix for v in VARIABLES),
        "timezone": "GMT",
        "timeformat": "unixtime",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
    }
    if vintage == "forecast":
        params["forecast_days"] = forecast_days
    else:
        assert start is not None and end is not None
        # +1 day so the radiation back-shift has a value for the final hour.
        params["start_date"] = start.isoformat()
        params["end_date"] = min(end + timedelta(days=1), date.today()).isoformat()
    if model:
        params["models"] = model
    return params


def _parse_one(
    result: dict[str, Any], zone: str, station: Station, vintage: Vintage
) -> pd.DataFrame:
    hourly = result["hourly"]
    suffix = PREVIOUS_DAY_SUFFIX if vintage == "day_ahead" else ""
    df = pd.DataFrame(
        {"ts_utc": pd.to_datetime(hourly["time"], unit="s", utc=True)}
        | {
            col: pd.to_numeric(pd.Series(hourly[var + suffix]), errors="coerce").astype(float)
            for var, col in VARIABLES.items()
        }
    )
    # radiation stamped at t = mean over (t-1h, t]  ->  interval starting at t-1h
    df["ghi_wm2"] = df["ghi_wm2"].shift(-1)
    df.insert(1, "zone", zone)
    df.insert(2, "station", station.id)
    df.insert(3, "vintage", vintage)
    return df
