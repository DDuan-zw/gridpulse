"""Calendar helpers. Convention everywhere: `ts_utc` = start of the hourly interval, in UTC."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("America/New_York")


def today_market() -> date:
    return datetime.now(MARKET_TZ).date()


def month_start(d: date) -> date:
    return d.replace(day=1)


def next_month(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def month_starts(start: date, end: date) -> list[date]:
    """First day of every month touched by [start, end] (inclusive)."""
    out, m = [], month_start(start)
    while m <= end:
        out.append(m)
        m = next_month(m)
    return out


def days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]
