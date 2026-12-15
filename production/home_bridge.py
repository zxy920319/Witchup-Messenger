"""RP4 only. Run in Home Assistant with the existing Home service client."""

import asyncio
import fcntl
import json
import os
import re
import socket
import struct
import sys
from datetime import UTC, datetime
from pathlib import Path

import aiohttp

ROOT = Path("/config/witchup-messenger")
WASTE = ROOT.parent / "waste-watch"
DOG = ROOT.parent / "dog-walk"
sys.path.insert(0, str(WASTE))
from notices import notice_id, put_notice
from worker import HA

SOCK = ROOT / "socket/home.sock"
STATE = ROOT / "mirror.json"
SCREEN = (ROOT / "screen-entity").read_text().strip()
if not re.fullmatch(r"switch\.[a-z0-9_]+", SCREEN):
    raise ValueError("Invalid mirror switch")
W = "waste-watch.collection.reminder"
D = "dog-walk.plan"


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def mirror(record, now):
    state = load(STATE)
    key = ("dogwalk" if record.get("type") == D else "reminder") + ":" + record["id"]
    if record["op"] == "clear":
        for prefix in ("dogwalk:", "reminder:"):
            state.get("mirror_notices", {}).pop(notice_id(prefix + record["id"]), None)
    else:
        notice = put_notice(state, ROOT, key, record["title"], record["message"], now)
        notice["expires_at"] = record["expires_at"]
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)


async def deliver(ha, r):
    ch = r["channel"]
    if ch == "probe":
        services = {s["domain"]: s["services"] for s in await ha.request("services")}
        assert phone() in services["notify"]
        assert all(
            x in services["persistent_notification"] for x in ("create", "dismiss")
        )
        assert "turn_on" in services["switch"]
        assert (await ha.request("states/" + SCREEN))["state"] in ("off", "on")
        return
    if not re.fullmatch("[0-9a-f]{32}", r["id"]) or r["op"] not in ("send", "clear"):
        raise ValueError()
    tag = "witchup_" + r["id"]
    clear = r["op"] == "clear"
    now = datetime.now(UTC)
    if not clear:
        if (
            r["type"]
            not in {"ha": [W], "phone": [D, W], "mirror": [W, D], "wake": [W, D]}[ch]
        ):
            raise ValueError()
        ttl = int((datetime.fromisoformat(r["expires_at"]) - now).total_seconds())
        if ttl <= 0:
            raise ValueError()
    if ch == "mirror":
        mirror(r, now)
    elif ch == "ha":
        if clear:
            await ha.request(
                "services/persistent_notification/dismiss", {"notification_id": tag}
            )
        else:
            await ha.notify(tag, r["title"], r["message"])
    elif ch == "phone":
        if clear:
            raise ValueError()
        await ha.request(
            "services/notify/" + phone(),
            {
                "title": r["title"],
                "message": r["message"],
                "data": {
                    "tag": tag,
                    "ttl": min(1800, ttl),
                    "priority": "high",
                    "url": "/dashboard-alpha/dog-walk"
                    if r["type"] == D
                    else "/dashboard-alpha",
                },
            },
        )
    elif ch == "wake" and not clear:
        await ha.request("services/switch/turn_on", {"entity_id": SCREEN})
    else:
        raise ValueError()


def phone():
    value = load(DOG / "config.json")["phone_service"]
    if not re.fullmatch("mobile_app_[a-z0-9_]+", value):
        raise ValueError()
    return value


async def main():
    os.umask(0o077)
    lock = (ROOT / "bridge.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    (ROOT / "bridge.pid").write_text(str(os.getpid()))
    async with aiohttp.ClientSession() as session:
        ha = HA(session)

        async def receive(reader, writer):
            result = b"unknown\n"
            try:
                peer = writer.get_extra_info("socket").getsockopt(
                    socket.SOL_SOCKET, socket.SO_PEERCRED, 12
                )
                if struct.unpack("3i", peer)[1] != 10001:
                    raise ValueError()
                async with asyncio.timeout(7):
                    await deliver(ha, json.loads(await reader.readline()))
                result = b"ok\n"
            except (KeyError, ValueError):
                result = b"denied\n"
            except Exception as exc:  # noqa: BLE001 - never disclose provider errors
                print(type(exc).__name__, flush=True)
            finally:
                writer.write(result)
                writer.close()

        SOCK.unlink(missing_ok=True)
        server = await asyncio.start_unix_server(receive, path=str(SOCK))
        os.chown(SOCK, 10001, 10001)
        os.chmod(SOCK, 0o600)
        async with server:
            await server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1:] == ["stop"]:
        import signal

        pid = int((ROOT / "bridge.pid").read_text())
        if str(Path(__file__)).encode() in Path(
            f"/proc/{pid}/cmdline"
        ).read_bytes().split(b"\0"):
            os.kill(pid, signal.SIGTERM)
    else:
        asyncio.run(main())
