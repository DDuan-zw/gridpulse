import json
from collections.abc import Callable
from datetime import date

import pandas as pd

from ne_loadforecast.config import Station
from ne_loadforecast.contracts import WeatherSchema
from ne_loadforecast.ingest.openmeteo import WEATHER_COLUMNS, _params, _parse_one

Read = Callable[[str], bytes]

BOSTON = ("ISNE.NEMA", Station(id="boston", lat=42.36, lon=-71.06))
NYC = ("NYIS.J", Station(id="nyc", lat=40.78, lon=-73.97))


def test_day_ahead_params_request_previous_day_variables() -> None:
    p = _params("day_ahead", [BOSTON, NYC], date(2025, 1, 1), date(2025, 1, 31), 3, None)
    assert all(v.endswith("_previous_day1") for v in p["hourly"].split(","))
    assert p["latitude"] == "42.3600,40.7800"
    assert p["end_date"] == "2025-02-01"  # one extra day for the radiation shift


def test_parse_previous_runs_fixture(fixture_bytes: Read) -> None:
    payload = json.loads(fixture_bytes("openmeteo_previous_runs.json"))
    # The fixture predates the full variable list; fill missing ones with nulls.
    for r in payload:
        n = len(r["hourly"]["time"])
        for v in ("relative_humidity_2m_previous_day1",):
            r["hourly"].setdefault(v, [None] * n)

    frames = [
        _parse_one(r, z, s, "day_ahead") for r, (z, s) in zip(payload, [BOSTON, NYC], strict=True)
    ]
    df = pd.concat(frames, ignore_index=True)
    WeatherSchema.validate(df)
    assert set(df["station"]) == {"boston", "nyc"}
    assert list(df.columns[4:]) == WEATHER_COLUMNS
    assert df["ts_utc"].min() == pd.Timestamp("2025-11-01", tz="UTC")


def test_radiation_is_shifted_to_interval_start(fixture_bytes: Read) -> None:
    payload = json.loads(fixture_bytes("openmeteo_previous_runs.json"))[0]
    payload["hourly"].setdefault("relative_humidity_2m_previous_day1", [None] * 48)
    raw = payload["hourly"]["shortwave_radiation_previous_day1"]
    df = _parse_one(payload, *BOSTON, "day_ahead")
    assert df["ghi_wm2"].iloc[10] == raw[11]
    assert pd.isna(df["ghi_wm2"].iloc[-1])
