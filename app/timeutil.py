"""Saat dilimi yardımcıları. Veritabanında UTC saklanır, gösterimde Europe/Istanbul kullanılır."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Europe/Istanbul")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(dt: datetime, naive_tz: str | ZoneInfo = "UTC") -> datetime:
    """Saat dilimi olmayan tarihleri `naive_tz` kabul ederek UTC'ye çevirir."""
    if dt.tzinfo is None:
        tz = ZoneInfo(naive_tz) if isinstance(naive_tz, str) else naive_tz
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def to_ist(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def parse_datetime(value: str | None, naive_tz: str | ZoneInfo = "UTC") -> datetime | None:
    """RFC 822 (RSS) ve ISO 8601 tarihlerini çözer; sonuç UTC'dir."""
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        # parsedate_to_datetime "-0000" için naive döndürür
        return to_utc(dt, naive_tz)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        return to_utc(datetime.fromisoformat(value.replace("Z", "+00:00")), naive_tz)
    except ValueError:
        return None
