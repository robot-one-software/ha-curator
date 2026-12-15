"""Wall-clock refresh scheduling in Home Assistant's time zone."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from homeassistant.util import dt as dt_util


def parse_time(value: str | None) -> time | None:
    """Parse a stored 'HH:MM[:SS]' string."""
    return dt_util.parse_time(value) if value else None


def hour_allowed(hour: int, interval: int, start: time | None, end: time | None) -> bool:
    """Whether a refresh runs at this local hour (minute zero)."""
    if start is None or end is None:
        return hour % interval == 0
    s, e = start.hour, end.hour
    in_window = s <= hour <= e if s <= e else (hour >= s or hour <= e)
    return in_window and ((hour - s) % 24) % interval == 0


def next_run(now: datetime, interval: int, start: time | None, end: time | None) -> datetime | None:
    """Next scheduled run strictly after ``now`` (aware datetime in, UTC out).

    Steps hour by hour in UTC so DST transitions neither skip nor repeat runs
    incorrectly; an active window of 08:00-20:00 hourly yields 13 runs.
    """
    local = dt_util.as_local(now)
    cursor = dt_util.as_utc(local.replace(minute=0, second=0, microsecond=0))
    for _ in range(24 * 8):
        cursor += timedelta(hours=1)
        if hour_allowed(dt_util.as_local(cursor).hour, interval, start, end):
            return cursor
    return None
