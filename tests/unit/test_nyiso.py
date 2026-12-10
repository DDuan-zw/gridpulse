"""Parsers against real NYISO files, including both DST transition days."""

from collections.abc import Callable
from datetime import date

import pandas as pd
import pytest

from ne_loadforecast.config import Topology
from ne_loadforecast.contracts import LoadForecastSchema, LoadSchema
from ne_loadforecast.ingest.nyiso import parse_isolf, parse_pal_integrated

Read = Callable[[str], bytes]


def _assert_contiguous_hours(df: pd.DataFrame, n_hours: int) -> None:
    for area, g in df.groupby("area"):
        ts = g["ts_utc"].sort_values()
        assert len(ts) == n_hours, area
        assert ts.is_unique, area
        assert (ts.diff().dropna() == pd.Timedelta(hours=1)).all(), area


@pytest.mark.parametrize(
    ("file", "n_hours"),
    [("20251102palIntegrated.csv", 25), ("20260308palIntegrated.csv", 23)],
)
def test_pal_integrated_dst_days(
    file: str, n_hours: int, fixture_bytes: Read, topology: Topology
) -> None:
    df = parse_pal_integrated(fixture_bytes(file), topology)
    LoadSchema.validate(df)
    assert df["area"].nunique() == 11
    _assert_contiguous_hours(df, n_hours)


def test_pal_integrated_first_hour_is_local_midnight(
    fixture_bytes: Read, topology: Topology
) -> None:
    df = parse_pal_integrated(fixture_bytes("20251102palIntegrated.csv"), topology)
    # 2025-11-02 00:00 EDT == 04:00 UTC (interval start)
    assert df["ts_utc"].min() == pd.Timestamp("2025-11-02 04:00", tz="UTC")


def test_isolf_fall_back_duplicate_hour(fixture_bytes: Read, topology: Topology) -> None:
    df = parse_isolf(fixture_bytes("20251102isolf.csv"), date(2025, 11, 2), topology)
    LoadForecastSchema.validate(df)
    assert set(df["area"]) == {*(z.id for z in topology.bas["NYIS"].zones), "NYIS"}
    # 6 days of forecast; the first day has 25 hours
    _assert_contiguous_hours(df, 6 * 24 + 1)


def test_isolf_spring_forward(fixture_bytes: Read, topology: Topology) -> None:
    df = parse_isolf(fixture_bytes("20260308isolf.csv"), date(2026, 3, 8), topology)
    _assert_contiguous_hours(df, 6 * 24 - 1)


def test_isolf_total_equals_sum_of_zones(fixture_bytes: Read, topology: Topology) -> None:
    df = parse_isolf(fixture_bytes("20251102isolf.csv"), date(2025, 11, 2), topology)
    wide = df.pivot_table(index="ts_utc", columns="area", values="forecast_mw")
    zone_sum = wide.drop(columns="NYIS").sum(axis=1)
    assert ((wide["NYIS"] - zone_sum).abs() <= 12).all()  # integer rounding per zone
