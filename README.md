# NE_LoadForecast ⚡

**Live probabilistic day-ahead electricity load forecasting for New England (ISO-NE) and New York (NYISO), with an end-to-end MLOps lifecycle on Azure.**

NE_LoadForecast forecasts tomorrow's hourly load (P10/P50/P90) for **21 hierarchical series**: the ISO-NE and NYISO totals plus their 8 + 11 load zones. Every forecast is scored daily against actuals **and against the grid operators' own published forecasts**.

> Status: ✅ Phase 1 (data) complete, Phase 2 (modeling) next. See the roadmap below.

## Why it's interesting
- **Live ground truth.** Actual load arrives within hours, so monitoring measures real accuracy, not simulated drift.
- **A real benchmark.** NYISO and ISO-NE publish their own day-ahead forecasts. NE_LoadForecast reports skill against them honestly.
- **Leakage-safe weather.** Models train on archived *day-ahead weather forecasts* (Open-Meteo Previous Runs API), not observed weather, so backtests reflect what is knowable at issue time.
- **Hierarchical.** Zone forecasts are reconciled so they sum to the ISO total.

## Data sources (all free)
| Source | Used for |
|---|---|
| [EIA-930](https://www.eia.gov/electricity/930-content/about.html) (API v2) | BA demand, BA day-ahead forecast, zonal demand |
| [NYISO MIS](https://mis.nyiso.com/public/) | Zonal actual load (`palIntegrated`), official zonal forecast (`isolf`) |
| [Open-Meteo](https://open-meteo.com/) | Observed, archived day-ahead, and live weather forecasts for 23 stations |

## Quickstart
```powershell
uv sync                                   # Python 3.12 + deps
copy .env.example .env                    # add your free EIA API key
uv run ne-loadforecast zones                    # show the area hierarchy
uv run ne-loadforecast ingest nyiso-load --start 2025-01-01
uv run ne-loadforecast ingest weather --vintage day_ahead --start 2025-01-01
uv run poe check                          # lint + types + unit tests
```
Data lands in `data/lake/raw/<source>/<dataset>/<YYYY-MM>.parquet`, or in Azure Blob when `NE_LOADFORECAST_LAKE_URI=abfs://...`.

## Conventions
- `ts_utc` = **start** of the hourly interval, in UTC. DST is handled at the parser boundary and tested on both transition days.
- Every frame is validated against a Pandera contract (`src/ne_loadforecast/contracts`) before it is written.
- Monthly partitions are rewritten whole, so ingest jobs are idempotent.

## Roadmap
- [x] 0. Scaffold: uv, ruff, mypy, pytest, CI, docker-compose
- [x] 1. Data: NYISO, EIA-930 and Open-Meteo clients, Pandera contracts, 2019→now backfill, [data-quality report](docs/data_quality.md)
- [ ] 2. Modeling: point-in-time features, LightGBM quantile, conformal, reconciliation, backtests, MLflow
- [ ] 3. Serving: FastAPI + Docker
- [ ] 4. Cloud: Terraform, Azure Container Apps, OIDC CI/CD
- [ ] 5. Monitoring: live scoring, Evidently drift, auto-retrain behind a promotion gate
- [ ] 6. Dashboard + docs
- [ ] 7. Chronos-2 challenger (local GPU fine-tune)
- [ ] 8. Agentic grid analyst (MCP server)

### Data findings that shape Phase 2
- **NYISO** zones sum to the BA total within 0.03%, and EIA-930 matches NYISO's own zonal load within 0.1%.
- **ISO-NE**: EIA-930's 8 zones do *not* sum to its BA total. The gap has a daily shape
  (≈ −790 MW at 3 am, ≈ +680 MW at noon ET), so the two are defined differently; the timestamps are not misaligned.
  The ISNE total target is therefore the sum of its zones (a coherent hierarchy), and the EIA ISNE total and
  forecast are used only as a benchmark.
- **EIA-930** occasionally publishes 0 MW; such hours are treated as missing.
- **Archived day-ahead weather**: temperature from 2021-03, other variables only from 2024-01.
  Observed weather covers 2019→now, which enables the forecast-vs-observed weather ablation.

See [`docs/adr/0001-stack-choices.md`](docs/adr/0001-stack-choices.md) for design decisions.
