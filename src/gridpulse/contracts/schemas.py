"""Data contracts enforced at every layer boundary (validate before writing to the lake)."""

from __future__ import annotations

from typing import Annotated

import pandas as pd
import pandera.pandas as pa
from pandera.typing import Series

UtcTs = Annotated[pd.DatetimeTZDtype, "ns", "UTC"]
BAS = ["NYIS", "ISNE"]


def _on_the_hour(s: pd.Series) -> pd.Series:
    return (s.dt.minute == 0) & (s.dt.second == 0)


class LoadSchema(pa.DataFrameModel):
    """Actual hourly load for a BA total or a zone."""

    ts_utc: Series[UtcTs]
    ba: Series[str] = pa.Field(isin=BAS)
    area: Series[str] = pa.Field(str_matches=r"^(NYIS|ISNE)(\.[A-Z]+)?$")
    load_mw: Series[float] = pa.Field(ge=0, le=60_000, nullable=True)
    source: Series[str]

    @pa.check("ts_utc")
    def hourly(cls, s: pd.Series) -> pd.Series:
        return _on_the_hour(s)

    @pa.dataframe_check
    def unique_key(cls, df: pd.DataFrame) -> pd.Series:
        return ~df.duplicated(["ts_utc", "area", "source"])

    @pa.dataframe_check
    def area_in_ba(cls, df: pd.DataFrame) -> pd.Series:
        return df["area"].str.split(".").str[0] == df["ba"]

    class Config:
        strict = True
        coerce = True


class LoadForecastSchema(pa.DataFrameModel):
    """Third-party (ISO / BA) load forecasts used as benchmarks."""

    issue_date: Series[pd.Timestamp]
    ts_utc: Series[UtcTs]
    ba: Series[str] = pa.Field(isin=BAS)
    area: Series[str] = pa.Field(str_matches=r"^(NYIS|ISNE)(\.[A-Z]+)?$")
    forecast_mw: Series[float] = pa.Field(ge=0, le=60_000, nullable=True)
    source: Series[str]

    @pa.check("ts_utc")
    def hourly(cls, s: pd.Series) -> pd.Series:
        return _on_the_hour(s)

    @pa.dataframe_check
    def unique_key(cls, df: pd.DataFrame) -> pd.Series:
        return ~df.duplicated(["issue_date", "ts_utc", "area", "source"])

    class Config:
        strict = True
        coerce = True


class EiaRegionSchema(pa.DataFrameModel):
    """EIA-930 BA-level series (D = demand, DF = day-ahead forecast, ...)."""

    ts_utc: Series[UtcTs]
    ba: Series[str] = pa.Field(isin=BAS)
    type: Series[str] = pa.Field(isin=["D", "DF", "NG", "TI"])
    value_mw: Series[float] = pa.Field(nullable=True)
    source: Series[str]

    @pa.dataframe_check
    def unique_key(cls, df: pd.DataFrame) -> pd.Series:
        return ~df.duplicated(["ts_utc", "ba", "type"])

    class Config:
        strict = True
        coerce = True


class WeatherSchema(pa.DataFrameModel):
    ts_utc: Series[UtcTs]
    zone: Series[str] = pa.Field(str_matches=r"^(NYIS|ISNE)\.[A-Z]+$")
    station: Series[str]
    vintage: Series[str] = pa.Field(isin=["observed", "day_ahead", "forecast"])
    temp_f: Series[float] = pa.Field(ge=-60, le=130, nullable=True)
    dewpoint_f: Series[float] = pa.Field(ge=-80, le=100, nullable=True)
    rh_pct: Series[float] = pa.Field(ge=0, le=100, nullable=True)
    wind_mph: Series[float] = pa.Field(ge=0, le=200, nullable=True)
    cloud_pct: Series[float] = pa.Field(ge=0, le=100, nullable=True)
    ghi_wm2: Series[float] = pa.Field(ge=0, le=1500, nullable=True)

    @pa.check("ts_utc")
    def hourly(cls, s: pd.Series) -> pd.Series:
        return _on_the_hour(s)

    @pa.dataframe_check
    def unique_key(cls, df: pd.DataFrame) -> pd.Series:
        return ~df.duplicated(["ts_utc", "station", "vintage"])

    class Config:
        strict = True
        coerce = True
