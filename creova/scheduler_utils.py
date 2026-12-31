from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

IST = timezone(timedelta(hours=5, minutes=30))

_WEEKDAY_MAP = {
    "mon": 0, "monday": 0,
    "tue": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}

COMMON_TIMEZONES = [
    "Asia/Kolkata",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "Europe/London",
    "Europe/Berlin",
    "Europe/Paris",
    "Asia/Dubai",
    "Asia/Singapore",
    "Asia/Tokyo",
    "Australia/Sydney",
    "UTC",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)


def get_zone(tz_name: Optional[str]) -> ZoneInfo:
    name = (tz_name or "Asia/Kolkata").strip() or "Asia/Kolkata"
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unsupported timezone '{name}'. Use a valid IANA timezone such as 'Asia/Kolkata' or 'America/New_York'.") from exc


def to_ist_label(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%Y-%m-%d %H:%M IST")


def to_local_label(dt: datetime, tz_name: str = "Asia/Kolkata") -> str:
    tz = get_zone(tz_name)
    local_dt = dt.astimezone(tz)
    abbr = local_dt.tzname() or tz_name
    return f"{local_dt.strftime('%Y-%m-%d %H:%M')} {abbr}"


def parse_hhmm(hhmm: str) -> tuple[int, int]:
    parts = (hhmm or "").strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format '{hhmm}'. Expected HH:MM.")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time out of range: '{hhmm}'.")
    return hour, minute


def _hhmm_to_minutes(hhmm: str) -> int:
    h, m = parse_hhmm(hhmm)
    return h * 60 + m


def validate_approval_window(
    *,
    automation_mode: str,
    platforms: list[str],
    approval_time_local: str,
    separate_approval_times: bool = False,
    ig_approval_time_local: Optional[str] = None,
    li_approval_time_local: Optional[str] = None,
    ig_publish_time_local: str = "09:00",
    li_publish_time_local: str = "11:00",
    min_review_window_minutes: int = 30,
) -> dict[str, Any]:
    """Validate approval time vs platform publishing times and minimum review window."""
    warnings: list[str] = []
    review_windows: dict[str, int] = {}

    if automation_mode != "approval_required":
        return {"valid": True, "warnings": [], "review_windows": review_windows}

    pub_map = {
        "instagram": ig_publish_time_local,
        "linkedin": li_publish_time_local,
    }
    app_map = {
        "instagram": ig_approval_time_local if (separate_approval_times and ig_approval_time_local) else approval_time_local,
        "linkedin": li_approval_time_local if (separate_approval_times and li_approval_time_local) else approval_time_local,
    }

    for plat in platforms:
        if plat not in pub_map:
            continue
        app_min = _hhmm_to_minutes(app_map[plat])
        pub_min = _hhmm_to_minutes(pub_map[plat])
        diff = pub_min - app_min
        review_windows[plat] = diff
        if diff <= 0:
            warnings.append(
                f"{plat.title()} approval time ({app_map[plat]}) is later than or equal to publishing time ({pub_map[plat]}). "
                "The post will target the next valid day or miss today's slot unless adjusted."
            )
        elif diff < min_review_window_minutes:
            warnings.append(
                f"{plat.title()} review window is only {diff} minute(s), below the recommended minimum of {min_review_window_minutes} minutes."
            )

    return {
        "valid": len(warnings) == 0,
        "warnings": warnings,
        "review_windows": review_windows,
    }


def is_scheduled_day_match(
    local_date: date,
    frequency: str = "daily",
    days_of_week: Optional[list[str]] = None,
    custom_dates: Optional[list[str]] = None,
) -> bool:
    """Return True if local_date matches the user's frequency rule."""
    if frequency == "daily":
        return True
    if frequency == "weekly":
        target_days = {_WEEKDAY_MAP[d.strip().lower()] for d in (days_of_week or []) if d.strip().lower() in _WEEKDAY_MAP}
        if not target_days:
            return local_date.weekday() in (0, 2, 4)
        return local_date.weekday() in target_days
    if frequency == "custom":
        date_str = local_date.strftime("%Y-%m-%d")
        return date_str in {d.strip()[:10] for d in (custom_dates or []) if d.strip()}
    return True


def compute_local_datetime_utc(local_date: date, hhmm: str, tz_name: str = "Asia/Kolkata") -> tuple[str, str]:
    """Convert a local date + HH:MM in an IANA timezone (DST-aware) into (utc_iso, local_label)."""
    hour, minute = parse_hhmm(hhmm)
    tz = get_zone(tz_name)
    local_dt = datetime(local_date.year, local_date.month, local_date.day, hour, minute, tzinfo=tz)
    return to_utc_iso(local_dt), to_local_label(local_dt, tz_name)


def compute_next_local_slot(
    publish_time_local: str,
    tz_name: str = "Asia/Kolkata",
    frequency: str = "daily",
    days_of_week: Optional[list[str]] = None,
    custom_dates: Optional[list[str]] = None,
    start_date_local: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> tuple[str, str]:
    """Compute the next DST-aware scheduled (utc_iso, local_label) slot for an IANA timezone."""
    hour, minute = parse_hhmm(publish_time_local)
    tz = get_zone(tz_name)
    ref_utc = now_utc or utc_now()
    now_local = ref_utc.astimezone(tz)

    if frequency == "custom" and custom_dates:
        candidates: list[datetime] = []
        for raw in custom_dates:
            text = raw.strip()
            if not text:
                continue
            try:
                if "T" in text or " " in text:
                    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=tz)
                    candidates.append(dt.astimezone(tz))
                else:
                    d = datetime.strptime(text, "%Y-%m-%d").date()
                    candidates.append(datetime(d.year, d.month, d.day, hour, minute, tzinfo=tz))
            except ValueError:
                continue
        future = sorted(c for c in candidates if c > now_local)
        if future:
            chosen = future[0]
            return to_utc_iso(chosen), to_local_label(chosen, tz_name)
        if candidates:
            chosen = sorted(candidates)[-1]
            return to_utc_iso(chosen), to_local_label(chosen, tz_name)

    base_date = now_local.date()
    if start_date_local:
        base_date = datetime.strptime(start_date_local.strip(), "%Y-%m-%d").date()

    candidate = datetime(base_date.year, base_date.month, base_date.day, hour, minute, tzinfo=tz)
    if candidate <= now_local:
        candidate += timedelta(days=1)

    if frequency == "weekly":
        target_days = {_WEEKDAY_MAP[d.strip().lower()] for d in (days_of_week or []) if d.strip().lower() in _WEEKDAY_MAP}
        if not target_days:
            target_days = {candidate.weekday()}
        for offset in range(8):
            probe = candidate + timedelta(days=offset)
            if probe.weekday() in target_days and probe > now_local:
                return to_utc_iso(probe), to_local_label(probe, tz_name)

    return to_utc_iso(candidate), to_local_label(candidate, tz_name)


def compute_next_ist_slot(
    publish_time_ist: str,
    frequency: str = "daily",
    days_of_week: Optional[list[str]] = None,
    custom_dates: Optional[list[str]] = None,
    start_date_ist: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> tuple[str, str]:
    """Compute the next scheduled (utc_iso, ist_label) slot for daily, weekly, or custom schedules."""
    hour, minute = parse_hhmm(publish_time_ist)
    ref_utc = now_utc or utc_now()
    now_ist = ref_utc.astimezone(IST)

    if frequency == "custom" and custom_dates:
        candidates: list[datetime] = []
        for raw in custom_dates:
            text = raw.strip()
            if not text:
                continue
            try:
                if "T" in text or " " in text:
                    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=IST)
                    candidates.append(dt.astimezone(IST))
                else:
                    d = datetime.strptime(text, "%Y-%m-%d").date()
                    candidates.append(datetime(d.year, d.month, d.day, hour, minute, tzinfo=IST))
            except ValueError:
                continue
        future = sorted(c for c in candidates if c > now_ist)
        if future:
            chosen = future[0]
            return to_utc_iso(chosen), to_ist_label(chosen)
        if candidates:
            chosen = sorted(candidates)[-1]
            return to_utc_iso(chosen), to_ist_label(chosen)

    base_date = now_ist.date()
    if start_date_ist:
        base_date = datetime.strptime(start_date_ist.strip(), "%Y-%m-%d").date()

    candidate = datetime(base_date.year, base_date.month, base_date.day, hour, minute, tzinfo=IST)
    if candidate <= now_ist:
        candidate += timedelta(days=1)

    if frequency == "weekly":
        target_days = {_WEEKDAY_MAP[d.strip().lower()] for d in (days_of_week or []) if d.strip().lower() in _WEEKDAY_MAP}
        if not target_days:
            target_days = {candidate.weekday()}
        for offset in range(8):
            probe = candidate + timedelta(days=offset)
            if probe.weekday() in target_days and probe > now_ist:
                return to_utc_iso(probe), to_ist_label(probe)

    return to_utc_iso(candidate), to_ist_label(candidate)


def compute_queue_slots(
    count: int,
    publish_time_ist: str,
    start_date_ist: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> list[tuple[str, str]]:
    """Assign one post per day in IST for Mode 2 content queue automation."""
    first_utc_iso, _ = compute_next_ist_slot(
        publish_time_ist=publish_time_ist,
        frequency="daily",
        start_date_ist=start_date_ist,
        now_utc=now_utc,
    )
    first_ist = datetime.fromisoformat(first_utc_iso.replace("Z", "+00:00")).astimezone(IST)
    slots: list[tuple[str, str]] = []
    for idx in range(count):
        slot_ist = first_ist + timedelta(days=idx)
        slots.append((to_utc_iso(slot_ist), to_ist_label(slot_ist)))
    return slots


def compute_retry_time(retry_count: int, now_utc: Optional[datetime] = None) -> str:
    """Return next retry timestamp in UTC ISO format with bounded exponential backoff."""
    delays_minutes = [2, 5, 15]
    idx = min(max(retry_count - 1, 0), len(delays_minutes) - 1)
    ref = now_utc or utc_now()
    return to_utc_iso(ref + timedelta(minutes=delays_minutes[idx]))
