"""One shared parser for ISO-8601 time strings (YouTube / Holodex style, "Z" = UTC)."""
from datetime import datetime


def parse_time(s):
    """'2026-01-02T03:04:05Z' -> epoch seconds (float), or None when it isn't a valid time.
    A time without zone is read as local time. A non-string raises AttributeError, as before."""
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
