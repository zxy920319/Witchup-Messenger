"""One-time transition from Home scheduling to the RP4 Hub calendar."""

import json
import os
import secrets
import sys
from pathlib import Path

os.umask(0o077)
service = Path("/service/service.json")
folder = Path("/hub")
cfg = json.loads(service.read_text())
assert not (folder / "producer").exists()
dates = json.load(sys.stdin)
assert 0 < len(dates) <= 366
assert not (folder / "collections.json").exists()
assert cfg["users"] == {"owner": ["household"]}
producer = secrets.token_urlsafe(36)
cfg["users"]["owner"].append("private")
cfg["desktop_audiences"] = {"owner": ["household", "private"]}
cfg["credentials"][producer] = {
    "role": "producer",
    "id": "witchup-hub",
    "audiences": ["household", "private"],
}
for route in cfg["routes"].values():
    assert route["audiences"] == ["household"]
    route["sources"].append("witchup-hub")
cfg["routes"]["phone"]["types"].append("waste-watch.collection.reminder")


def save(path, data, uid):
    tmp = path.with_suffix(".pending")
    with tmp.open("x") as f:
        f.write(data)
    os.chown(tmp, uid, uid)
    tmp.replace(path)


save(folder / "collections.json", json.dumps(dates), 65534)
save(service, json.dumps(cfg), 10001)
save(folder / "producer", producer, 65534)
print("Hub producer and calendar input ready")
