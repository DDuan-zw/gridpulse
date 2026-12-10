import pandas as pd

from ne_loadforecast.quality import coverage, zone_sum_vs_total


def test_coverage_counts_missing_hours() -> None:
    ts = pd.date_range("2025-01-01", periods=5, freq="h", tz="UTC").delete(2)
    df = pd.DataFrame({"ts_utc": ts, "area": "NYIS.J", "load_mw": [1.0, None, 3.0, 4.0]})
    row = coverage(df, "area").iloc[0]
    assert row["hours_expected"] == 5
    assert row["hours_missing"] == 1
    assert row["null_values"] == 1


def test_zone_sum_vs_total() -> None:
    ts = pd.Timestamp("2025-01-01", tz="UTC")
    zonal = pd.DataFrame(
        {"ba": "NYIS", "ts_utc": ts, "area": ["NYIS.A", "NYIS.B"], "load_mw": [40.0, 61.0]}
    )
    totals = pd.DataFrame({"ba": ["NYIS"], "ts_utc": [ts], "value_mw": [100.0]})
    stats = zone_sum_vs_total(zonal, totals)
    assert stats.loc["NYIS", "mean"] == 1.0


def test_zero_readings_are_excluded_from_consistency() -> None:
    """EIA occasionally publishes 0 MW; those hours must not produce inf errors."""
    ts = pd.date_range("2025-01-01", periods=2, freq="h", tz="UTC")
    zonal = pd.DataFrame(
        {
            "ba": "NYIS",
            "ts_utc": ts.repeat(2),
            "area": ["NYIS.A", "NYIS.B"] * 2,
            "load_mw": [50.0, 50.0, 0.0, 50.0],
        }
    )
    totals = pd.DataFrame({"ba": "NYIS", "ts_utc": ts, "value_mw": [100.0, 0.0]})
    stats = zone_sum_vs_total(zonal, totals)
    assert stats.loc["NYIS", "count"] == 1
    assert stats.loc["NYIS", "max"] == 0.0
