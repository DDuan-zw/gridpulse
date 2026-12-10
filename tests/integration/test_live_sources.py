"""Live smoke tests against the real APIs (network). Run: `uv run poe test-integration`."""

from datetime import datetime, timedelta

import pandas as pd
import pytest

from ne_loadforecast.config import Topology, get_settings
from ne_loadforecast.contracts import LoadSchema, WeatherSchema
from ne_loadforecast.ingest import eia, nyiso, openmeteo
from ne_loadforecast.ingest.http import make_client
from ne_loadforecast.timeutils import today_market

pytestmark = pytest.mark.integration


def test_nyiso_current_month(topology: Topology) -> None:
    with make_client() as c:
        files = nyiso.fetch_month(c, "palIntegrated", today_market())
    assert files, "no daily files for the current month"
    df = parse = nyiso.parse_pal_integrated(next(iter(files.values())), topology)
    LoadSchema.validate(parse)
    assert df["area"].nunique() == 11


def test_openmeteo_forecast_two_stations(topology: Topology) -> None:
    stations = topology.stations()[:2]
    with make_client() as c:
        df = openmeteo.fetch(c, "forecast", stations, forecast_days=2, pause_s=0)
    WeatherSchema.validate(df)
    assert df["temp_f"].notna().mean() > 0.9


@pytest.mark.skipif(get_settings().eia_api_key is None, reason="no EIA key")
def test_eia_hour_convention_matches_nyiso(topology: Topology) -> None:
    """EIA zone J vs NYISO zone J: the best-aligned shift must be zero."""
    day = today_market() - timedelta(days=10)
    start = datetime(day.year, day.month, day.day)
    key = get_settings().eia_api_key
    assert key is not None
    with make_client() as c:
        e = eia.fetch_subregion(
            c, key.get_secret_value(), "NYIS", start, start + timedelta(days=2), topology
        )
        n = pd.concat(
            nyiso.parse_pal_integrated(b, topology)
            for b in nyiso.fetch_month(c, "palIntegrated", day).values()
        )
    e = e[e["area"] == "NYIS.J"].set_index("ts_utc")["load_mw"]
    n = n[n["area"] == "NYIS.J"].set_index("ts_utc")["load_mw"]
    errs = {h: (e - n.shift(h, freq="h")).abs().mean() for h in (-1, 0, 1)}
    assert min(errs, key=lambda h: errs[h]) == 0, errs
