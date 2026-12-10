# ADR-0001: Stack choices

- Status: accepted
- Date: 2026-12-07

## Context
NE_LoadForecast is a portfolio-grade, live, day-ahead load forecasting platform for ISO-NE and NYISO.
Constraints: free public data, Azure, about $20/month of cloud spend, and a single maintainer.

## Decisions
| Concern | Choice | Why |
|---|---|---|
| Env / packaging | `uv`, Python 3.12, src layout | Fast, lockfile-reproducible, same in CI and Docker |
| Task runner | `poethepoet` (`uv run poe ...`) | Cross-platform; no `make` on Windows |
| Storage | Parquet on Azure Blob (ADLS Gen2) via `fsspec`; Azurite locally | Cheap, columnar, provider-agnostic paths |
| Query / features | DuckDB | SQL over Parquet, no server to run |
| Data contracts | Pandera | Typed schemas enforced at every layer boundary |
| Orchestration | Prefect flows on Azure Container Apps Jobs | Retries and observability without an always-on scheduler |
| Tracking / registry | MLflow 3 (Azure ML workspace backend) | Industry standard; managed backend with no standing compute |
| Serving | FastAPI on Azure Container Apps (scale-to-zero) | Cheap, container-native, revision-based rollbacks |
| Monitoring | Evidently + live accuracy vs actuals + App Insights | Drift and real ground truth, both arriving daily |
| IaC / CI | Terraform + GitHub Actions with OIDC to Azure | No long-lived secrets |
| FM challenger | Chronos-2, fine-tuned on the local RTX 3070 Ti | No cloud GPU spend; train anywhere, promote through one gate |

## Data timing convention (important)
- All timestamps are stored as **`ts_utc` = start of the hourly interval, in UTC**.
- Weather for training comes from the Open-Meteo **Previous Runs API** (`*_previous_day1`). That is the forecast made about one day earlier, which is what is known when a day-ahead forecast is issued. The Historical Forecast API is *not* used for training: it stitches the first hours of each run (lead ≈ 0–6 h), so it overstates skill.

## Consequences
- Self-hosted MLflow is only for local dev. If Azure ML's MLflow registry lacks alias support, fall back to registry tags (see the Phase-0 spike).
