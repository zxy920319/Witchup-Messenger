"""Enable invalidation-only owner access, without wildcard grants."""

import json
import os
from pathlib import Path

os.umask(0o077)
service = Path("/service/service.json")
acl = Path("/broker/acl")
cfg = json.loads(service.read_text())
assert not cfg.get("gateway")
assert set(cfg["users"]) == {"owner"}
(producer,) = [
    p
    for p in cfg["credentials"].values()
    if p["id"] == "witchup-hub" and p["role"] == "producer"
]
producer["board_user"] = "owner"
cfg["gateway"] = True
original = acl.read_text()
assert original.splitlines() == [
    "user messenger",
    "topic write witchup/v1/services/messenger/status",
    "topic write witchup/v1/users/owner/notices",
]
for path, data, uid in [
    (
        acl,
        original
        + "topic read witchup/v1/users/owner/notices\ntopic readwrite witchup/v1/users/owner/board\n",
        1883,
    ),
    (service, json.dumps(cfg), 10001),
]:
    tmp = path.with_suffix(".pending")
    with tmp.open("x") as f:
        f.write(data)
    os.chown(tmp, uid, uid)
    tmp.replace(path)
