"""Data-lake access over fsspec: a local folder in dev, Azure Blob (abfs://) in the cloud.

Layout (all Parquet, one file per partition, overwritten idempotently):
    raw/<source>/<dataset>/<YYYY-MM>.parquet
"""

from __future__ import annotations

import io
from pathlib import Path

import fsspec
import pandas as pd

from ne_loadforecast.config import REPO_ROOT, get_settings


class Lake:
    def __init__(self, uri: str | None = None) -> None:
        uri = uri or get_settings().lake_uri
        if "://" not in uri:  # plain local path, relative to the repo root
            path = Path(uri)
            uri = (path if path.is_absolute() else REPO_ROOT / path).as_posix()
        self.uri = uri
        self.fs, self.root = fsspec.core.url_to_fs(uri)

    def path(self, rel: str) -> str:
        return f"{self.root.rstrip('/')}/{rel.lstrip('/')}"

    def exists(self, rel: str) -> bool:
        return bool(self.fs.exists(self.path(rel)))

    def write_parquet(self, df: pd.DataFrame, rel: str) -> str:
        target = self.path(rel)
        self.fs.makedirs(target.rsplit("/", 1)[0], exist_ok=True)
        buf = io.BytesIO()
        df.to_parquet(buf, index=False)
        with self.fs.open(target, "wb") as f:
            f.write(buf.getvalue())
        return target

    def list(self, rel_glob: str) -> list[str]:
        return sorted(self.fs.glob(self.path(rel_glob)))

    def read_parquet(self, rel_glob: str) -> pd.DataFrame:
        files = self.list(rel_glob)
        if not files:
            return pd.DataFrame()
        frames = []
        for f in files:
            with self.fs.open(f, "rb") as fh:
                frames.append(pd.read_parquet(fh))
        return pd.concat(frames, ignore_index=True)
