"""Read the legacy pure calendar functions only. Use synthetic schedule inputs."""

import runpy
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from examples.calendar_bridge import waste


def compare(core):
    cfg = {
        "calendar_year": 2026,
        "overrides": {
            "2026-03-29": ["mixed"],
            "2026-10-25": ["organic"],
            "2026-12-16": [],
            "2026-12-23": ["recycling", "organic"],
        },
        "recycling_anchor": "2026-01-07",
        "mixed_organic_anchor": "2026-01-14",
        "reminder_time": "19:00",
    }
    count = 0
    for offset in range(365):
        day = date(2026, 1, 1) + timedelta(days=offset)
        kinds = core["collections"](day, cfg)
        event = waste(day, kinds)
        for hm in ("18:59", "19:00", "23:59"):
            now = datetime.fromisoformat(
                str(day - timedelta(days=1)) + "T" + hm
            ).replace(tzinfo=ZoneInfo("Europe/London"))
            expected = core["reminder_key"](now, cfg)
            actual = (
                day.isoformat()
                if event
                and event[0] <= now < datetime.fromisoformat(event[1]["expires_at"])
                else None
            )
            if expected != actual:
                raise AssertionError((now, expected, actual))
            count += 1
    print(f"PASS {count} legacy comparisons using synthetic collection dates")


if __name__ == "__main__":
    compare(runpy.run_path(sys.argv[1]))
