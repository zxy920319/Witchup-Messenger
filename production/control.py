"""Run as the service UID inside an ephemeral maintenance container."""

import json
import sqlite3
import sys
from pathlib import Path
from urllib.request import Request, urlopen

path = Path("/run/private/service.json")
action = sys.argv[1]
if action != "backup":
    c = json.loads(path.read_text())
if action in ("enable", "pause"):
    c["routes"]["phone"]["retract"] = False
    c["paused"] = action == "pause"
    tmp = path.with_suffix(".tmp")
    with tmp.open("x") as f:
        tmp.chmod(0o600)
        json.dump(c, f)
    tmp.replace(path)
elif action == "backup":
    import time

    p = Path("/backups") / f"notices-{time.time_ns()}.sqlite"
    p.touch(mode=0o600, exist_ok=False)
    with (
        sqlite3.connect("file:/data/notices.sqlite?mode=ro", uri=True) as db,
        sqlite3.connect(p) as snap,
    ):
        db.backup(snap)
        with sqlite3.connect(":memory:") as restored:
            snap.backup(restored)
            assert restored.execute("pragma integrity_check").fetchone() == ("ok",)
            assert not restored.execute("pragma foreign_key_check").fetchall()
            assert (
                restored.execute("select count(*) from notices").fetchone()
                == snap.execute("select count(*) from notices").fetchone()
            )
    print("snapshot and restore verified")
    for old in p.parent.glob("notices-*.sqlite"):
        stamp = old.stem.removeprefix("notices-")
        if (
            stamp.isdecimal()
            and len(stamp) == 19
            and int(stamp) < time.time_ns() - 14 * 86400 * 10**9
            and not old.is_symlink()
        ):
            old.unlink()
elif action == "metrics":
    key = next(k for k, v in c["credentials"].items() if v["role"] == "operator")
    with urlopen(
        Request(
            "http://127.0.0.1:8787/v1/metrics",
            headers={"Authorization": "Bearer " + key},
        ),
        timeout=4,
    ) as resp:
        print("paused", c["paused"], json.load(resp))
else:
    raise ValueError()
