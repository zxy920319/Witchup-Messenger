"""Executable producer contract for Hub integration tests. No production scheduler."""

import json
import sqlite3
from datetime import UTC, datetime, time, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

from messenger.delivery import NoRedirect


def utc(t):
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def waste(day, kinds, zone="Europe/London", at="19:00", slot="evening", revision=1):
    if kinds is None:
        raise LookupError("collection calendar exhausted")
    if not kinds:
        return None
    local = ZoneInfo(zone)
    due = datetime.combine(day - timedelta(days=1), time.fromisoformat(at), local)
    expiry = datetime.combine(day, time.min, local)
    return due, {
        "version": 1,
        "source": "witchup-hub",
        "type": "waste-watch.collection.reminder",
        "audience": "household",
        "key": f"calendar/waste/{day.isoformat()}/{slot}",
        "revision": revision,
        "priority": "normal",
        "title": "Collection tomorrow",
        "message": "Put out " + ", ".join(kinds) + ".",
        "expires_at": utc(expiry),
        "actions": [],
    }


def terminate(body, revision, operation="cancel"):
    return {
        **{k: body[k] for k in ("version", "source", "audience", "key")},
        "revision": revision,
        "operation": operation,
    }


def maintenance(day, zone="Europe/London"):
    """Home raises a distinct operational alert when the schedule runs out."""
    local = ZoneInfo(zone)
    return {
        "version": 1,
        "source": "witchup-home",
        "audience": "household",
        "type": "waste-watch.calendar.exhausted",
        "key": f"maintenance/waste/{day.isoformat()}",
        "priority": "normal",
        "title": "Collection calendar needs updating",
        "message": "Import the next collection schedule before sending reminders.",
        "revision": 1,
        "actions": [],
        "expires_at": utc(datetime.combine(day + timedelta(days=7), time.min, local)),
    }


def http_sender(url, token):
    endpoint = urlsplit(url)
    if endpoint.scheme != "https" and not (
        endpoint.scheme == "http" and endpoint.hostname == "127.0.0.1"
    ):
        raise ValueError("use HTTPS outside the local lab")

    def send(body):
        req = Request(
            url.rstrip("/") + "/v1/notices",
            json.dumps(body).encode(),
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        try:
            with build_opener(NoRedirect).open(req, timeout=5) as response:
                return json.load(response)
        except HTTPError as exc:
            exc.close()
            if exc.code < 500 and exc.code != 429:
                raise
            raise ConnectionError from exc
        except URLError as exc:
            raise ConnectionError from exc

    return send


class Outbox:
    """One Hub worker. Persist an exact payload before attempting HTTP delivery."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            key TEXT PRIMARY KEY, rev INTEGER, due REAL, payload TEXT,
            state TEXT, receipt TEXT, predecessor TEXT)""")

    def schedule(self, due, body, channel="local-preview", predecessor=None):
        if channel != "messenger":
            return
        utc(due)
        with self.db:
            self._put(due, body, predecessor)

    def _put(self, due, body, predecessor=None):
        data = json.dumps(body, sort_keys=True)
        existing = self.db.execute(
            "SELECT * FROM jobs WHERE key=?", (body["key"],)
        ).fetchone()
        if existing and existing["rev"] >= body["revision"]:
            if existing["payload"] == data:
                return
            raise ValueError("stale edit")
        self.db.execute(
            "INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,'pending',NULL,?)",
            (body["key"], body["revision"], due.timestamp(), data, predecessor),
        )

    def replace(self, old, due, new, now):
        if old["key"] == new["key"]:
            raise ValueError("replacement requires new key")
        utc(now)
        utc(due)
        with self.db:
            self._put(now, terminate(old, old["revision"] + 1))
            self._put(due, new, old["key"])

    def tick(self, now, send, walk_status=lambda _: None):
        utc(now)
        events = []
        for job in self.db.execute(
            """SELECT * FROM jobs WHERE due<=? AND
                state IN ('pending','watch') ORDER BY due,rowid""",
            (now.timestamp(),),
        ).fetchall():
            key = job["key"]
            body = json.loads(job["payload"])
            if (
                job["predecessor"]
                and not self.db.execute(
                    "SELECT 1 FROM jobs WHERE key=? AND state='accepted'",
                    (job["predecessor"],),
                ).fetchone()
            ):
                continue
            if "expires_at" in body and now >= datetime.fromisoformat(
                body["expires_at"]
            ):
                with self.db:
                    self.db.execute(
                        "UPDATE jobs SET state='expired' WHERE key=?", (key,)
                    )
                events.append((key, "expired"))
                continue
            walk = body.get("type") == "dog-walk.reminder"
            if walk:
                try:
                    completed = walk_status(key)
                except (ConnectionError, TimeoutError):
                    completed = None
                if type(completed) is not bool:
                    events.append((key, "unknown"))
                    continue
                if completed is True:
                    body = terminate(body, job["rev"] + 1, "resolve")
                    self.schedule(now, body, "messenger")
                    walk = False
                elif job["state"] == "watch":
                    continue
            try:
                receipt = send(body)
            except (TimeoutError, ConnectionError):
                events.append((key, "retry"))
                continue
            if receipt["revision"] != body["revision"] or not receipt["id"]:
                raise ValueError("unexpected receipt")
            state = "watch" if walk else "accepted"
            with self.db:
                self.db.execute(
                    "UPDATE jobs SET state=?,receipt=? WHERE key=? AND rev=?",
                    (state, receipt["id"], key, body["revision"]),
                )
            events.append((key, state))
        return events
