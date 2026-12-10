from datetime import datetime

import httpx
import pandas as pd
import respx

from ne_loadforecast.config import Topology
from ne_loadforecast.contracts import EiaRegionSchema, LoadSchema
from ne_loadforecast.ingest import eia


def test_region_period_is_hour_ending() -> None:
    rows = [
        {"period": "2025-01-01T05", "respondent": "ISNE", "type": "D", "value": "12000"},
        {"period": "2025-01-01T05", "respondent": "ISNE", "type": "DF", "value": 12100},
    ]
    df = eia.parse_region(rows)
    EiaRegionSchema.validate(df)
    assert (df["ts_utc"] == pd.Timestamp("2025-01-01 04:00", tz="UTC")).all()
    assert df["value_mw"].tolist() == [12000.0, 12100.0]


def test_subregion_maps_to_zone_ids(topology: Topology) -> None:
    rows = [
        {"period": "2025-01-01T05", "subba": "ZONJ", "parent": "NYIS", "value": "5000"},
        {"period": "2025-01-01T05", "subba": "UNKNOWN", "parent": "NYIS", "value": "1"},
    ]
    df = eia.parse_subregion(rows, "NYIS", topology)
    LoadSchema.validate(df)
    assert df["area"].tolist() == ["NYIS.J"]


def test_empty_month_writes_nothing(tmp_path: object) -> None:
    """Subregion data lags BA totals: an empty month must be skipped, not crash."""
    from datetime import date

    from ne_loadforecast.ingest.pipeline import _write_month
    from ne_loadforecast.storage import Lake

    lake = Lake(str(tmp_path))
    empty = eia.parse_subregion([], "NYIS", None)  # type: ignore[arg-type]
    assert _write_month(lake, empty, date(2026, 12, 1), "raw/eia/subregion", LoadSchema) == []


@respx.mock
def test_paging_reads_every_page() -> None:
    route = respx.get(f"{eia.BASE_URL}/region-data/data/")
    page = lambda n: {"response": {"total": "3", "data": [{"i": n}]}}  # noqa: E731
    route.side_effect = [httpx.Response(200, json=page(i)) for i in range(3)]
    with httpx.Client() as client:
        rows = eia._paged(client, "region-data", [("api_key", "x")])
    assert [r["i"] for r in rows] == [0, 1, 2]
    assert route.call_count == 3


@respx.mock
def test_api_key_is_sent_as_query_param() -> None:
    route = respx.get(f"{eia.BASE_URL}/region-data/data/").mock(
        return_value=httpx.Response(200, json={"response": {"total": 0, "data": []}})
    )
    with httpx.Client() as client:
        eia.fetch_region(client, "secret", ["ISNE"], datetime(2025, 1, 1), datetime(2025, 1, 2))
    q = route.calls.last.request.url.params
    assert q["api_key"] == "secret"
    assert q.get_list("facets[type][]") == ["D", "DF"]
