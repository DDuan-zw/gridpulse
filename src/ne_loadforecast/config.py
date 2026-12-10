"""Runtime settings (env vars / .env) and the static area topology (configs/zones.yaml)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NE_LOADFORECAST_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    eia_api_key: SecretStr | None = None
    lake_uri: str = "data/lake"
    zones_file: Path = REPO_ROOT / "configs" / "zones.yaml"
    http_timeout_s: float = 60.0
    # Generic client name only: no personal contact details in outbound requests.
    user_agent: str = "ne-loadforecast/0.1"


class Station(BaseModel):
    id: str
    lat: float
    lon: float
    weight: float = 1.0


class Zone(BaseModel):
    id: str
    name: str
    eia_subba: str
    stations: list[Station]
    nyiso_name: str | None = None
    ptid: int | None = None
    isone_id: int | None = None


class BalancingAuthority(BaseModel):
    code: str
    name: str
    eia_respondent: str
    zones: list[Zone]


class Topology(BaseModel):
    timezone: str
    bas: dict[str, BalancingAuthority]

    def zones(self) -> list[Zone]:
        return [z for ba in self.bas.values() for z in ba.zones]

    def zone_ba(self) -> dict[str, str]:
        """zone id -> BA code."""
        return {z.id: code for code, ba in self.bas.items() for z in ba.zones}

    def stations(self) -> list[tuple[str, Station]]:
        """(zone id, station) for every station; a station may serve only one zone."""
        return [(z.id, s) for z in self.zones() for s in z.stations]

    def nyiso_name_to_area(self) -> dict[str, str]:
        mapping = {z.nyiso_name: z.id for z in self.bas["NYIS"].zones if z.nyiso_name}
        mapping["NYISO"] = "NYIS"  # system total column in isolf
        return mapping

    def eia_subba_to_area(self, ba: str) -> dict[str, str]:
        return {z.eia_subba: z.id for z in self.bas[ba].zones}


def _load_topology(path: Path) -> Topology:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    for code, ba in raw["bas"].items():
        ba["code"] = code
    return Topology.model_validate(raw)


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_topology() -> Topology:
    return _load_topology(get_settings().zones_file)
