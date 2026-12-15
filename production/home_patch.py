"""Apply narrowly scoped changes to verified Home sources, preserving local line endings."""

import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = {
    "waste-watch/worker.py": "f4149b7e767fa58497572fe3e41efd4962b6cd58d691426f922f9ee4867cda56",
    "dog-walk/worker.py": "912b25f1677c11d2a7982cee58c6d924d00c390435ba104cb32707a1bdec3594",
    "waste-watch/mirror_io.py": "00d854a763238a3c0158a687deb79b2e948af26cadac1e1e9740b47eb574432d",
}


def transform(name, raw):
    newline = "\r\n" if b"\r\n" in raw else "\n"
    s = raw.decode().replace("\r\n", "\n")
    if name == "dog-walk/worker.py":
        s = (
            s[: s.index("        day=", s.index("    async def remind"))]
            + """        import runpy
        await runpy.run_path('/config/witchup-messenger/senders.py')['dog'](self,now)

"""
            + s[s.index("    async def tick") :]
        )
    elif name == "waste-watch/worker.py":
        s = (
            s[: s.index("        sent = self.state.get('reminders'")]
            + """        import runpy
        kinds = collections(datetime.fromisoformat(key).date(),self.config) if key else []
        await runpy.run_path('/config/witchup-messenger/senders.py')['waste'](self,now,key,kinds)
"""
            + s[s.index("        if time.monotonic()-self.housekeeping_at") :]
        )
    else:
        s = s.replace(
            "    if action=='read':",
            """    inbox=ROOT.parent/'witchup-messenger'
    shared=inbox/'mirror.json'
    if action in ('read','ack') and shared.exists():
        state.setdefault('mirror_notices',{}).update(json.loads(shared.read_text()).get('mirror_notices',{}))
    if action=='read':""",
        )
    compile(s, name, "exec")
    return s.replace("\n", newline).encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def install():
    import fcntl

    root = Path("/config")
    os.umask(0o077)
    folder = root / "witchup-messenger"
    with (folder / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = {name: (root / name).read_bytes() for name in BASE}
        assert all(digest(raw) == BASE[name] for name, raw in current.items())
        new = {name: transform(name, raw) for name, raw in current.items()}
        now = datetime.now(ZoneInfo("Europe/London"))
        assert "08:05" < now.strftime("%H:%M") < "18:45"
        assert not json.loads((root / "waste-watch/state.json").read_text()).get(
            "active_reminder"
        )
        assert not json.loads((root / "dog-walk/state.json").read_text()).get(
            "delivery_error"
        )
        print("baseline and cutover window confirmed", flush=True)
        if sys.argv[1] == "check":
            return
        assert sys.argv[1] == "install"
        backup = folder / "baseline"
        backup.mkdir()
        for name, raw in current.items():
            (backup / name.replace("/", "_")).write_bytes(raw)
            (root / name).with_suffix(".next").write_bytes(new[name])
        for name, expected in BASE.items():
            assert digest((root / name).read_bytes()) == expected
            (root / name).with_suffix(".next").replace(root / name)
            assert (root / name).read_bytes() == new[name]
            print(name, digest(new[name]))


if __name__ == "__main__":
    install()
