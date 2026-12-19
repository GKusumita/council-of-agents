"""User-facing civil time; event timestamps remain UTC."""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import os

def local_zone():
    name = os.environ.get("COUNCIL_TIMEZONE", "Asia/Kolkata")
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name in ("Asia/Kolkata", "Asia/Calcutta"):
            return timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")
        raise

def local_now():
    return datetime.now(local_zone())

def local_datetime(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return result.replace(tzinfo=local_zone()) if result.tzinfo is None else result.astimezone(local_zone())
