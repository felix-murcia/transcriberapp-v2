"""Single source of timestamps: naive UTC, matching the naive DateTime columns."""
from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
