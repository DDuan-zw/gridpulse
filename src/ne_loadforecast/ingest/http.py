"""Shared HTTP client with retries on transient failures (429 / 5xx / network)."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from ne_loadforecast.config import get_settings

log = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class RetryableHTTPError(Exception):
    pass


def make_client() -> httpx.Client:
    s = get_settings()
    return httpx.Client(
        timeout=s.http_timeout_s,
        headers={"User-Agent": s.user_agent},
        follow_redirects=True,
    )


@retry(
    retry=retry_if_exception_type((RetryableHTTPError, httpx.TransportError)),
    wait=wait_exponential_jitter(multiplier=2, max=60),
    stop=stop_after_attempt(6),
    before_sleep=before_sleep_log(log, logging.WARNING),
    reraise=True,
)
def get(client: httpx.Client, url: str, params: Any = None) -> httpx.Response:
    """GET with retries. Non-retryable errors (e.g. 404) raise httpx.HTTPStatusError."""
    resp = client.get(url, params=params)
    if resp.status_code in RETRYABLE_STATUS:
        raise RetryableHTTPError(f"{resp.status_code} from {resp.url}")
    resp.raise_for_status()
    return resp
