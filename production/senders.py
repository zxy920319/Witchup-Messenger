"""Loaded by RP4 Home workers. Source data stays in Home until a reminder is due."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path("/config/witchup-messenger")


def stamp(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def notice(key, kind, title, message, end, revision=1):
    return {
        "version": 1,
        "source": "witchup-home",
        "audience": "household",
        "key": key,
        "type": kind,
        "priority": "normal",
        "title": title,
        "message": message,
        "actions": [],
        "expires_at": stamp(end),
        "revision": revision,
    }


async def submit(session, body):
    import aiohttp

    headers = {"Authorization": "Bearer " + (ROOT / "producer").read_text()}
    async with session.post(
        "http://127.0.0.1:8787/v1/notices",
        headers=headers,
        json=body,
        allow_redirects=False,
        timeout=aiohttp.ClientTimeout(total=5),
    ) as res:
        if res.status not in (200, 201):
            raise RuntimeError("Messenger unavailable")
        receipt = await res.json()
        if receipt["revision"] != body["revision"]:
            raise RuntimeError("Revision mismatch")
        return receipt["id"]


async def dog(worker, now):
    if not "07:30" <= now.strftime("%H:%M") < "08:00":
        return
    day = now.date().isoformat()
    delivery = worker.state.setdefault("delivery", {})
    if delivery.get("date") != day:
        delivery.clear()
        delivery["date"] = day
    if delivery.get("resolved") or any(
        delivery.get(k) == "sent" for k in ("phone", "mirror", "wake")
    ):
        return
    records = worker.state.get("walk_records", {})
    if worker.state.get("session_version") != 1 or not isinstance(records, dict):
        worker.state["delivery_error"] = "WalkStatusUnavailable"
        return
    completed = any(
        day in (row.get("date"), row.get("returned_date")) for row in records.values()
    )
    if completed:
        if not (delivery.get("receipt") or delivery.get("request")):
            return
        if delivery.get("retry_resolve") and now < datetime.fromisoformat(
            delivery["retry_resolve"]
        ):
            return
        try:
            await submit(
                worker.ha.session,
                {
                    "version": 1,
                    "source": "witchup-home",
                    "audience": "household",
                    "key": "dogwalk/" + day,
                    "revision": 2,
                    "operation": "resolve",
                },
            )
            delivery["resolved"] = True
            delivery.pop("request", None)
            worker.state.pop("delivery_error", None)
        except Exception as exc:  # noqa: BLE001 - bounded retry while relevant
            delivery["retry_resolve"] = (now + timedelta(seconds=30)).isoformat()
            worker.state["delivery_error"] = type(exc).__name__
        worker.save()
        return
    if delivery.get("receipt") or worker.state.get("active_walk"):
        return
    if delivery.get("next_try") and now < datetime.fromisoformat(delivery["next_try"]):
        return
    delivery["next_try"] = (now + timedelta(seconds=60)).isoformat()
    if "request" not in delivery:
        try:
            message = (await worker.plan(now))["message"]
        except Exception as exc:  # noqa: BLE001 - preserve the weather fallback
            worker.state["error"] = type(exc).__name__
            message = "今日天气预报暂不可用，无法判断遛狗时段；请出门前查看天气。"
        delivery["request"] = notice(
            "dogwalk/" + day,
            "dog-walk.plan",
            (ROOT / "walk-title").read_text().strip()
            if (ROOT / "walk-title").exists()
            else "🐕 今日遛狗建议",
            message,
            now.replace(hour=8, minute=0, second=0, microsecond=0),
        )
        worker.save()
    if worker.state.get("active_walk") or any(
        day in (row.get("date"), row.get("returned_date"))
        for row in worker.state.get("walk_records", {}).values()
    ):
        return
    try:
        delivery["receipt"] = await submit(worker.ha.session, delivery["request"])
        delivery.pop("request")
        worker.state.pop("delivery_error", None)
    except Exception as exc:  # noqa: BLE001 - retain request and keep sensors running
        worker.state["delivery_error"] = type(exc).__name__
    worker.save()


async def waste(worker, now, key, kinds):
    if (ROOT / "hub-collections").exists():
        return
    state = worker.state
    last = state.get("messenger_waste", {})
    target = last.get("date")
    if target and target <= now.date().isoformat():
        state.pop("messenger_waste")
        worker.save()
        last = {}
    if not key and not last:
        return
    if key and not last and key in state.get("reminders", []):
        return
    if (
        last
        and last.get("kinds") == kinds
        and last.get("date") == key
        and last.get("receipt")
    ):
        return
    if last and last.get("cancelled") and not key:
        return
    day = key or target
    rev = last.get("revision", 0) + 1
    if (
        last.get("pending")
        and ((key is None) == (last["pending"].get("operation") == "cancel"))
        and last.get("kinds") == kinds
    ):
        body = last["pending"]
    else:
        body = (
            notice(
                "waste/" + day,
                "waste-watch.collection.reminder",
                "明天收哪种垃圾",
                worker.reminder_message(day),
                datetime.fromisoformat(day).replace(tzinfo=now.tzinfo),
                rev,
            )
            if key
            else {
                "version": 1,
                "source": "witchup-home",
                "audience": "household",
                "key": "waste/" + day,
                "revision": rev,
                "operation": "cancel",
            }
        )
        last = state["messenger_waste"] = {
            "date": day,
            "kinds": kinds,
            "revision": rev,
            "pending": body,
        }
        worker.save()
    last["receipt"] = await submit(worker.ha.session, body)
    last.pop("pending")
    last["cancelled"] = body.get("operation") == "cancel"
    if not last["cancelled"] and day not in state.get("reminders", []):
        state["reminders"] = (state.get("reminders", []) + [day])[-20:]
    worker.save()
