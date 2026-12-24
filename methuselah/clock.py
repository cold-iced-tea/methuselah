"""Time helpers, duration/schedule parsing, and deterministic RNG utilities."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import random
import re
from typing import Any

DEFAULT_START_TIME = "2260-08-14T06:50:00Z"

_DURATION_TOKEN_RE = re.compile(r"(\d+)\s*([wdhms])", re.IGNORECASE)
_DURATION_UNITS_SECONDS = {
    "w": 7 * 86400,
    "d": 86400,
    "h": 3600,
    "m": 60,
    "s": 1,
}

_DAY_NAME_MAP = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}


def parse_sim_time(ts: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into a timezone-aware datetime."""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_sim_time(dt: datetime) -> str:
    """Format a datetime as canonical ISO-8601 UTC string with trailing Z."""
    utc_dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def format_human_time(ts: str | None) -> str:
    """Format an ISO simulation timestamp as readable prose, e.g. 'Tuesday 14 August, 06:50'."""
    if not ts:
        return ""
    try:
        dt = parse_sim_time(ts)
    except ValueError:
        return str(ts)
    return f"{dt.strftime('%A')} {dt.day} {dt.strftime('%B')}, {dt.strftime('%H:%M')}"


_MONTH_NAME_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_WEEKDAY_SPEC_RE = re.compile(
    r"^(?:(?:by|until|next|this|on)\s+)?"
    r"(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
    r"(?:\s+(?:at\s+)?(\d{1,2}:\d{2}))?$",
    re.IGNORECASE,
)

_CALENDAR_DAY_MONTH_RE = re.compile(
    r"^(?:(?:by|until|on)\s+)?(\d{1,2})\s+([a-z]+)(?:\s+(?:at\s+)?(\d{1,2}:\d{2}))?$",
    re.IGNORECASE,
)

_CALENDAR_MONTH_DAY_RE = re.compile(
    r"^(?:(?:by|until|on)\s+)?([a-z]+)\s+(\d{1,2})(?:\s+(?:at\s+)?(\d{1,2}:\d{2}))?$",
    re.IGNORECASE,
)

_CLOCK_UNTIL_RE = re.compile(
    r"^(?:(?:until|by|to|at)\s+)?(?:(tomorrow|tonight|today)\s+(?:at\s+)?)?(\d{1,2}):(\d{2})$",
    re.IGNORECASE,
)


def parse_duration_seconds(spec: str | int | float, *, now_iso: str | None = None) -> int:
    """Parse duration like '90m', '4h', '2d', '12w', '6h10m', 'until 18:00', or a weekday/date ('Friday', 'tomorrow', '16 August')."""
    if isinstance(spec, (int, float)):
        if spec < 0:
            raise ValueError(f"Duration must be non-negative: {spec}")
        return int(spec)
    text = spec.strip()
    if not text:
        raise ValueError("Empty duration string")
    if text.isdigit():
        raise ValueError(f"Duration '{spec}' must include a unit (s, m, h, d, w)")

    low = text.lower()
    # Explicit clock target like "until 18:00", "18:00", "tomorrow 05:30"
    clk_m = _CLOCK_UNTIL_RE.match(text)
    if clk_m:
        day_word = (clk_m.group(1) or "").lower()
        hh, mm = int(clk_m.group(2)), int(clk_m.group(3))
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError(f"Invalid clock time in duration: '{spec}'")
        base_dt = parse_sim_time(now_iso or DEFAULT_START_TIME)
        target = base_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if day_word == "tomorrow":
            target += timedelta(days=1)
        elif target <= base_dt:
            target += timedelta(days=1)
        return int((target - base_dt).total_seconds())
    # Natural relative words & weekdays (Ninth additions: durations accept weekdays)
    if low in ("tomorrow", "tonight", "next day") or _WEEKDAY_SPEC_RE.match(text) or _CALENDAR_DAY_MONTH_RE.match(text) or _CALENDAR_MONTH_DAY_RE.match(text):
        base_dt = parse_sim_time(now_iso or DEFAULT_START_TIME)
        if low in ("tomorrow", "next day"):
            return 86400
        if low == "tonight":
            target = base_dt.replace(hour=20, minute=0, second=0, microsecond=0)
            if target <= base_dt:
                target += timedelta(days=1)
            return int((target - base_dt).total_seconds())

        wm = _WEEKDAY_SPEC_RE.match(text)
        if wm:
            target_wd = _DAY_NAME_MAP[wm.group(1).lower()]
            hm = wm.group(2)
            days_ahead = (target_wd - base_dt.weekday()) % 7
            if hm:
                hh, mm = (int(x) for x in hm.split(":"))
                if not (0 <= hh <= 23 and 0 <= mm <= 59):
                    raise ValueError(f"Invalid time in duration: '{spec}'")
                target = (base_dt + timedelta(days=days_ahead)).replace(hour=hh, minute=mm, second=0, microsecond=0)
                if target <= base_dt:
                    target += timedelta(days=7)
                return int((target - base_dt).total_seconds())
            if days_ahead == 0 or low.startswith("next "):
                days_ahead = days_ahead if days_ahead > 0 else 7
            return days_ahead * 86400

        cm1 = _CALENDAR_DAY_MONTH_RE.match(text)
        cm2 = _CALENDAR_MONTH_DAY_RE.match(text)
        if cm1 or cm2:
            if cm1:
                day_num, month_str, hm = int(cm1.group(1)), cm1.group(2).lower(), cm1.group(3)
            else:
                month_str, day_num, hm = cm2.group(1).lower(), int(cm2.group(2)), cm2.group(3)  # type: ignore[union-attr]
            if month_str in _MONTH_NAME_MAP:
                month_num = _MONTH_NAME_MAP[month_str]
                hh, mm = (int(x) for x in hm.split(":")) if hm else (base_dt.hour, base_dt.minute)
                year = base_dt.year
                try:
                    target = base_dt.replace(year=year, month=month_num, day=day_num, hour=hh, minute=mm, second=0, microsecond=0)
                except ValueError as exc:
                    raise ValueError(f"Invalid date in duration: '{spec}'") from exc
                if target <= base_dt:
                    target = target.replace(year=year + 1)
                return int((target - base_dt).total_seconds())

    pos = 0
    total = 0
    for match in _DURATION_TOKEN_RE.finditer(text):
        between = text[pos : match.start()].strip()
        if between:
            raise ValueError(f"Invalid duration syntax: '{spec}'")
        value = int(match.group(1))
        unit = match.group(2).lower()
        total += value * _DURATION_UNITS_SECONDS[unit]
        pos = match.end()
    if pos == 0 or text[pos:].strip():
        raise ValueError(f"Invalid duration syntax: '{spec}'")
    return total


def add_duration(
    ts: str,
    *,
    seconds: int = 0,
    minutes: int = 0,
    hours: int = 0,
    days: int = 0,
    weeks: int = 0,
) -> str:
    """Return a new canonical ISO-8601 UTC timestamp shifted by the given duration."""
    dt = parse_sim_time(ts)
    delta = timedelta(
        seconds=seconds,
        minutes=minutes,
        hours=hours,
        days=days,
        weeks=weeks,
    )
    return format_sim_time(dt + delta)


def add_duration_spec(ts: str, spec: str | int | float) -> str:
    """Shift timestamp by a duration string like '90m', '3d', '9w', or a weekday like 'Friday'."""
    return add_duration(ts, seconds=parse_duration_seconds(spec, now_iso=ts))


def seconds_between(start_ts: str, end_ts: str) -> int:
    """Return whole seconds from start_ts to end_ts."""
    return int((parse_sim_time(end_ts) - parse_sim_time(start_ts)).total_seconds())


def weekday_and_minutes(ts: str) -> tuple[int, int]:
    """Return (weekday [0=Mon..6=Sun], minutes_since_midnight [0..1439])."""
    dt = parse_sim_time(ts)
    return dt.weekday(), dt.hour * 60 + dt.minute


def weekday_name(ts: str) -> str:
    """Return English weekday name for a sim timestamp."""
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return names[parse_sim_time(ts).weekday()]


def parse_time_of_day_minutes(value: Any) -> int:
    """Parse '06:30', '24:00', 6, or 1440 into minutes since midnight [0..1440]."""
    if isinstance(value, int):
        if 0 <= value <= 24:
            return value * 60
        if 0 <= value <= 1440:
            return value
        raise ValueError(f"Invalid time of day integer: {value}")
    text = str(value).strip()
    if ":" in text:
        parts = text.split(":")
        h = int(parts[0])
        m = int(parts[1])
        return h * 60 + m
    if text.isdigit():
        h = int(text)
        return h * 60 if h <= 24 else h
    raise ValueError(f"Invalid time of day: {value!r}")


def parse_days_spec(value: Any) -> set[int]:
    """Parse schedule days specification into a set of weekday ints (0=Mon..6=Sun)."""
    if value is None:
        return {0, 1, 2, 3, 4, 5, 6}
    if isinstance(value, list):
        result: set[int] = set()
        for item in value:
            result.update(parse_days_spec(item))
        return result
    if isinstance(value, int):
        if 0 <= value <= 6:
            return {value}
        raise ValueError(f"Invalid weekday int: {value}")
    text = str(value).strip().lower()
    if text in ("*", "all", "daily", "everyday", "every day", "mon-sun"):
        return {0, 1, 2, 3, 4, 5, 6}
    if text in ("weekdays", "weekday", "workdays"):
        return {0, 1, 2, 3, 4}
    if text in ("weekends", "weekend"):
        return {5, 6}
    if "," in text:
        result = set()
        for part in text.split(","):
            result.update(parse_days_spec(part))
        return result
    if "-" in text:
        left, right = [p.strip() for p in text.split("-", 1)]
        start = _DAY_NAME_MAP[left]
        end = _DAY_NAME_MAP[right]
        if start <= end:
            return set(range(start, end + 1))
        return set(range(start, 7)) | set(range(0, end + 1))
    if text in _DAY_NAME_MAP:
        return {_DAY_NAME_MAP[text]}
    raise ValueError(f"Unrecognized days spec: {value!r}")


def is_minute_in_range(minute: int, start_minute: int, end_minute: int) -> bool:
    """Check if minute-of-day [0..1439] falls in [start, end), supporting midnight wrap."""
    if start_minute == end_minute:
        return True
    if start_minute < end_minute:
        return start_minute <= minute < end_minute
    return minute >= start_minute or minute < end_minute


def deterministic_rng(seed: int, *parts: Any) -> random.Random:
    """Create a deterministic Random instance derived from seed and domain parts."""
    h = hashlib.sha256()
    h.update(str(seed).encode("utf-8"))
    for part in parts:
        h.update(b"\x1f")
        h.update(str(part).encode("utf-8"))
    digest_int = int.from_bytes(h.digest()[:16], "big")
    return random.Random(digest_int)


def deterministic_float(seed: int, *parts: Any) -> float:
    """Return a deterministic float in [0.0, 1.0)."""
    return deterministic_rng(seed, *parts).random()
