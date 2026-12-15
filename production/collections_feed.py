"""Run in HA and pipe directly to the restricted Hub import on the same host."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, "/config/waste-watch")
from core import collections, kinds_text, reminder_key

cfg = json.loads(Path("/config/waste-watch/config.json").read_text())
now = datetime.now(ZoneInfo(cfg["timezone"]))
assert cfg["calendar_year"] == now.year and cfg["reminder_time"] == "19:00"
assert "08:05" < now.strftime("%H:%M") < "18:45"
dates = []
for i in range(1, 367):
    day = now.date() + timedelta(days=i)
    if day.year != now.year:
        break
    kinds = collections(day, cfg)
    if kinds:
        due = now.replace(hour=19, minute=0, second=0, microsecond=0) + timedelta(
            days=i - 1
        )
        assert due == due.replace(tzinfo=ZoneInfo("Europe/Dublin"))
        assert reminder_key(due, cfg) == day.isoformat()
        dates.append({"Day": day.isoformat(), "Label": kinds_text(kinds)})
assert dates
print(json.dumps(dates))
