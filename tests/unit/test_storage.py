from pathlib import Path

import pandas as pd

from ne_loadforecast.storage import Lake


def test_roundtrip_and_overwrite(tmp_path: Path) -> None:
    lake = Lake(str(tmp_path))
    df = pd.DataFrame(
        {"ts_utc": pd.date_range("2025-01-01", periods=3, freq="h", tz="UTC"), "x": [1.0, 2.0, 3.0]}
    )
    lake.write_parquet(df, "raw/test/2025-01.parquet")
    lake.write_parquet(df.head(2), "raw/test/2025-01.parquet")  # idempotent overwrite
    lake.write_parquet(df, "raw/test/2025-02.parquet")
    out = lake.read_parquet("raw/test/*.parquet")
    assert len(out) == 5
    assert str(out["ts_utc"].dt.tz) == "UTC"


def test_missing_glob_returns_empty(tmp_path: Path) -> None:
    assert Lake(str(tmp_path)).read_parquet("raw/none/*.parquet").empty
