"""Data-quality report over the raw lake: coverage, gaps, and cross-source consistency."""

from __future__ import annotations

import pandas as pd

from ne_loadforecast.storage import Lake


def coverage(df: pd.DataFrame, key: str, ts: str = "ts_utc") -> pd.DataFrame:
    """Per-series first/last timestamp, expected vs present hours, missing and null counts."""
    rows = []
    for k, g in df.groupby(key):
        t = g[ts]
        expected = int((t.max() - t.min()) / pd.Timedelta(hours=1)) + 1
        present = t.nunique()
        value_col = next(c for c in ("load_mw", "value_mw", "temp_f") if c in g)
        rows.append(
            {
                key: k,
                "first": t.min(),
                "last": t.max(),
                "hours_expected": expected,
                "hours_missing": expected - present,
                "null_values": int(g[value_col].isna().sum()),
                "nonpositive": int((g[value_col] <= 0).sum()) if value_col != "temp_f" else 0,
            }
        )
    return pd.DataFrame(rows)


def _zone_gap(zonal: pd.DataFrame, totals: pd.DataFrame) -> pd.DataFrame:
    """Hourly sum-of-zones vs BA total. Hours with a non-positive value anywhere are
    source errors (EIA occasionally publishes 0 MW) and are excluded."""
    bad = zonal[zonal["load_mw"] <= 0].groupby(["ba", "ts_utc"]).size()
    zsum = zonal.groupby(["ba", "ts_utc"])["load_mw"].sum(min_count=1).rename("zone_sum")
    tot = totals.set_index(["ba", "ts_utc"])["value_mw"].rename("total")
    j = pd.concat([zsum, tot], axis=1, join="inner").dropna()
    j = j[(j["total"] > 0) & ~j.index.isin(bad.index)]
    j["gap_mw"] = j["zone_sum"] - j["total"]
    j["pct_err"] = j["gap_mw"] / j["total"] * 100
    return j


def zone_sum_vs_total(zonal: pd.DataFrame, totals: pd.DataFrame) -> pd.DataFrame:
    """Compare sum of zones with the BA total (EIA demand), as % error statistics."""
    j = _zone_gap(zonal, totals)
    return j.groupby("ba")["pct_err"].describe(percentiles=[0.01, 0.5, 0.99]).round(3)


def zone_gap_by_hour(zonal: pd.DataFrame, totals: pd.DataFrame) -> pd.DataFrame:
    """Median MW gap (zones - total) by local hour: a diurnal shape means the BA total
    and the zones are defined differently, not that timestamps are misaligned."""
    j = _zone_gap(zonal, totals).reset_index()
    j["hour_et"] = j["ts_utc"].dt.tz_convert("America/New_York").dt.hour
    return j.pivot_table(index="hour_et", columns="ba", values="gap_mw", aggfunc="median").round(0)


def eia_vs_nyiso(eia_zonal: pd.DataFrame, nyiso: pd.DataFrame) -> pd.DataFrame:
    """Same NYISO zones from two sources: mean absolute % difference per zone."""
    a = eia_zonal[eia_zonal["ba"] == "NYIS"].set_index(["area", "ts_utc"])["load_mw"]
    b = nyiso.set_index(["area", "ts_utc"])["load_mw"]
    j = pd.concat([a.rename("eia"), b.rename("nyiso")], axis=1, join="inner").dropna()
    j = j[(j["nyiso"] > 0) & (j["eia"] > 0)]
    j["ape"] = (j["eia"] - j["nyiso"]).abs() / j["nyiso"] * 100
    return j.groupby("area")["ape"].agg(["mean", "median", "max", "count"]).round(3)


def build_report(lake: Lake | None = None) -> str:
    lake = lake or Lake()
    out = ["# NE_LoadForecast data-quality report", ""]

    def section(title: str, df: pd.DataFrame) -> None:
        out.extend([f"## {title}", "", df.to_markdown() if not df.empty else "_no data_", ""])

    nyiso = lake.read_parquet("raw/nyiso/pal_integrated/*.parquet")
    eia_reg = lake.read_parquet("raw/eia/region/*.parquet")
    eia_sub = lake.read_parquet("raw/eia/subregion/*.parquet")
    wx_da = lake.read_parquet("raw/weather/day_ahead/*.parquet")
    wx_obs = lake.read_parquet("raw/weather/observed/*.parquet")
    isolf = lake.read_parquet("raw/nyiso/isolf/*.parquet")

    if not nyiso.empty:
        section("NYISO zonal load coverage", coverage(nyiso, "area"))
    if not eia_reg.empty:
        eia_reg = eia_reg.assign(series=eia_reg["ba"] + ":" + eia_reg["type"])
        section("EIA-930 BA series coverage", coverage(eia_reg, "series"))
    if not eia_sub.empty:
        section("EIA-930 zonal coverage", coverage(eia_sub, "area"))
        if not eia_reg.empty:
            d = eia_reg[eia_reg["type"] == "D"]
            section("Sum of zones vs BA total (% error)", zone_sum_vs_total(eia_sub, d))
            section(
                "Sum of zones minus BA total, median MW by hour (ET)", zone_gap_by_hour(eia_sub, d)
            )
        if not nyiso.empty:
            section("EIA vs NYISO, same zones (abs % diff)", eia_vs_nyiso(eia_sub, nyiso))
    if not isolf.empty:
        out += [
            "## NYISO isolf",
            "",
            f"{isolf['issue_date'].nunique()} issue dates, "
            f"{isolf['issue_date'].min():%Y-%m-%d} -> {isolf['issue_date'].max():%Y-%m-%d}",
            "",
        ]
    for name, wx in (("day-ahead", wx_da), ("observed", wx_obs)):
        if wx.empty:
            continue
        wx = wx.assign(year=wx["ts_utc"].dt.year)
        cols = ["temp_f", "dewpoint_f", "wind_mph", "cloud_pct", "ghi_wm2"]
        section(
            f"Weather {name}: non-null share by year",
            wx.groupby("year")[cols].count().div(wx.groupby("year").size(), axis=0).round(3),
        )
    return "\n".join(out)
