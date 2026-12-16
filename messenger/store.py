"""One service process owns the database. Network calls run outside transactions."""

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from .gateway import Gateway
from .policy import (
    CHANNELS,
    Conflict,
    Forbidden,
    check,
    eligibility,
    identifier,
    preferences,
    validate,
)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Store:
    def __init__(self, path, config, clock=time.time):
        self.config = config
        self.gateway = Gateway(config["users"]) if config.get("gateway") else None
        self.clock = clock
        self.lock = threading.RLock()
        for user, grants in config.get("desktop_audiences", {}).items():
            check(user in config["users"] and isinstance(grants, list))
            for grant in grants:
                identifier(grant)
        for user, grants in config["users"].items():
            identifier(user)
            check(isinstance(grants, list))
            for grant in grants:
                identifier(grant)
        for principal in config["credentials"].values():
            identifier(principal["id"])
            if principal["role"] == "producer":
                check(isinstance(principal["audiences"], list))
                for audience in principal["audiences"]:
                    identifier(audience)
        for name, r in config["routes"].items():
            identifier(name)
            check(isinstance(r["audiences"], list))
            for audience in r["audiences"]:
                identifier(audience)
            check(r["user"] in config["users"] and r["channel"] in CHANNELS)
            check(
                type(r.get("escalate_after", 0)) is int
                and r.get("escalate_after", 0) >= 0
            )
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_name("schema.sql").read_text())
        with self.transaction() as db:
            db.execute("UPDATE work SET state='uncertain' WHERE state='sending'")

    @contextmanager
    def transaction(self):
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield self.db

    def backup(self, path):
        with self.lock, closing(sqlite3.connect(path)) as target:
            self.db.backup(target)

    def count(self, key):
        self.db.execute(
            "INSERT INTO counters VALUES(?,1) ON CONFLICT(name) DO UPDATE SET total=total+1",
            (key,),
        )

    def changed(self, id, user=None):
        if self.gateway:
            for target in ([user] if user else self.config["users"]):
                self.gateway.signal(target, "notices")
        self.db.execute(
            """INSERT INTO changes(id,revision,user,created)
          SELECT n.id,n.revision,r.user,? FROM notices n JOIN recipients r USING(id)
          WHERE n.id=? AND (? IS NULL OR r.user=?)""",
            (self.clock(), id, user, user),
        )

    def stop(self, id, user=None):
        now = self.clock()
        self.db.execute(
            """UPDATE work SET state='stopped',updated=? WHERE id=? AND
           (? IS NULL OR user=?) AND state='pending' AND op='send'""",
            (now, id, user, user),
        )
        # A newer revision must not be cleared by a late retry of an older clear.
        for row in self.db.execute(
            """SELECT * FROM work WHERE id=? AND (? IS NULL OR user=?)
          AND op='send' AND state IN ('sending','accepted','uncertain')
          AND revision=(SELECT revision FROM notices WHERE id=?)""",
            (id, user, user, id),
        ):
            route = self.config["routes"].get(row["destination"])
            if route and route["channel"] != "wake" and route.get("retract", True):
                self.queue(
                    id, row["revision"], row["user"], row["destination"], "clear", now
                )

    def queue(self, id, rev, user, dest, op, due):
        self.db.execute(
            """INSERT INTO work(id,revision,user,destination,op,due,updated)
          VALUES(?,?,?,?,?,?,?) ON CONFLICT(id,revision,destination,op) DO NOTHING""",
            (id, rev, user, dest, op, due, self.clock()),
        )

    def expire(self):
        now = self.clock()
        for row in self.db.execute(
            "SELECT id FROM notices WHERE state='active' AND expires<=?", (now,)
        ).fetchall():
            id = row["id"]
            self.stop(id)
            self.db.execute(
                "UPDATE notices SET state='expired',updated=? WHERE id=?", (now, id)
            )
            self.changed(id)
            self.count("expired")

    def submit(self, principal, body):
        expires = validate(body, principal)
        payload = encode(body)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        identity = body["source"], body["audience"], body["key"]
        rev = body["revision"]
        with self.transaction() as db:
            self.expire()
            now = self.clock()
            old = db.execute(
                "SELECT * FROM notices WHERE source=? AND audience=? AND key=?",
                identity,
            ).fetchone()
            id = old["id"] if old else uuid.uuid4().hex
            if old and rev <= old["revision"]:
                if rev != old["revision"] or old["digest"] != digest:
                    raise Conflict
                self.count("duplicates")
                return {"id": id, "revision": rev, "state": old["state"]}
            if old:
                if db.execute("SELECT 1 FROM decisions WHERE id=?", (id,)).fetchone():
                    raise Conflict
                self.stop(id)
            state = {"cancel": "cancelled", "resolve": "resolved", "upsert": "active"}[
                body.get("operation", "upsert")
            ]
            if expires is not None and expires <= now:
                state = "expired"
                self.count("expired")
            db.execute(
                """INSERT INTO notices VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,digest=excluded.digest,
                body=COALESCE(excluded.body,notices.body),state=excluded.state,updated=excluded.updated,
                expires=excluded.expires""",
                (
                    id,
                    *identity,
                    rev,
                    digest,
                    payload if expires is not None else None,
                    state,
                    now,
                    expires,
                ),
            )
            db.execute("DELETE FROM reminders WHERE id=?", (id,))
            db.execute("DELETE FROM push_queue WHERE id=?", (id,))
            if state == "active":
                db.execute("DELETE FROM recipients WHERE id=?", (id,))
                for user, grants in self.config["users"].items():
                    if identity[1] not in grants:
                        continue
                    db.execute(
                        "INSERT INTO recipients(id,user) VALUES(?,?)", (id, user)
                    )
                    from .push import enqueue

                    enqueue(self, user, id, rev, body)
                    for dest, route in self.config["routes"].items():
                        if (
                            route["user"] == user
                            and eligibility(body, route, {}, now) == "send"
                        ):
                            self.queue(
                                id,
                                rev,
                                user,
                                dest,
                                "send",
                                now + route.get("escalate_after", 0),
                            )
            self.changed(id)
            return {"id": id, "revision": rev, "state": state}

    def settings(self, user, value=None):
        with self.transaction() as db:
            if value is not None:
                preferences(value)
                if self._settings(user).get("digest") != value.get("digest"):
                    from .push import scheduled

                    db.execute(
                        "UPDATE push_queue SET due=? WHERE device IN (SELECT device FROM push_devices WHERE user=?)",
                        (scheduled(value, self.clock()), user),
                    )
                db.execute(
                    "INSERT OR REPLACE INTO preferences VALUES(?,?)",
                    (user, encode(value)),
                )
                if self.gateway:
                    self.gateway.signal(user, "notices")
            return self._settings(user)

    def _settings(self, user):
        row = self.db.execute(
            "SELECT settings FROM preferences WHERE user=?", (user,)
        ).fetchone()
        return json.loads(row[0]) if row else {}

    def inbox(self, user, history=False, device=None):
        with self.transaction() as db:
            self.expire()
            from .policy import selected

            items = []
            prefs = self._settings(user)
            self.wake()
            sleeping = {
                r[0]
                for r in db.execute("SELECT id FROM reminders WHERE user=?", (user,))
            }
            for row in db.execute(
                """SELECT n.*,r.read,r.acknowledged,r.dismissed,d.result FROM notices n
                JOIN recipients r USING(id) LEFT JOIN decisions d USING(id) WHERE r.user=? AND body IS NOT NULL AND
                (? OR (state='active' AND dismissed=0)) ORDER BY updated DESC,id""",
                (user, history),
            ):
                if row["audience"] not in self.config["users"].get(user, []):
                    continue
                body = json.loads(row["body"])
                if not history and row["id"] in sleeping:
                    continue
                if (
                    not history
                    and not device
                    and (
                        not prefs.get("inbox", True)
                        or not selected(body, "inbox", prefs)
                    )
                ):
                    continue
                if not device:
                    body["updated"] = row["updated"]
                if row["result"]:
                    body["outcome"] = row["result"]
                if device:
                    if device["user"] != user or history:
                        raise Forbidden
                    if (
                        eligibility(body, device, self._settings(user), self.clock())
                        != "send"
                    ):
                        continue
                    items.append(
                        {
                            **{k: body[k] for k in ("title", "message", "expires_at")},
                            "id": row["id"],
                            "revision": row["revision"],
                        }
                    )
                    continue
                if row["state"] != "active" or not self.config.get("interactive"):
                    body["actions"] = []
                items.append(
                    {
                        **body,
                        **{
                            k: row[k]
                            for k in (
                                "id",
                                "revision",
                                "state",
                                "read",
                                "acknowledged",
                                "dismissed",
                            )
                        },
                    }
                )
                if history and len(items) >= 250:
                    break
            return items

    def wake(self):
        for id, user, rev in self.db.execute(
            "SELECT id,user,revision FROM reminders WHERE due<=?", (self.clock(),)
        ).fetchall():
            self.db.execute("DELETE FROM reminders WHERE id=? AND user=?", (id, user))
            row = self.db.execute(
                "SELECT body FROM notices WHERE id=? AND revision=? AND state='active' AND expires>?",
                (id, rev, self.clock()),
            ).fetchone()
            if row:
                self.db.execute(
                    "UPDATE recipients SET read=0 WHERE id=? AND user=?", (id, user)
                )
                from .push import enqueue

                enqueue(self, user, id, rev, json.loads(row[0]))
                self.changed(id, user)

    def act(self, user, id, rev, action, choice=None):
        check(type(rev) is int and isinstance(action, str))
        with self.transaction() as db:
            self.expire()
            row = db.execute(
                """SELECT n.*,r.dismissed FROM notices n JOIN recipients r USING(id)
                WHERE id=? AND user=?""",
                (id, user),
            ).fetchone()
            if not row or row["audience"] not in self.config["users"].get(user, []):
                raise Forbidden
            if row["revision"] != rev or row["state"] != "active" or row["dismissed"]:
                raise Conflict
            if action == "snooze":
                check(type(choice) is int and choice in (15, 60, 1440))
                due = self.clock() + 60 * choice
                check(row["expires"] > due)
                db.execute(
                    "INSERT OR REPLACE INTO reminders VALUES(?,?,?,?)",
                    (id, user, rev, due),
                )
                db.execute(
                    "DELETE FROM push_queue WHERE id=? AND device IN (SELECT device FROM push_devices WHERE user=?)",
                    (id, user),
                )
                self.changed(id, user)
                return
            if action == "unread":
                db.execute(
                    "UPDATE recipients SET read=0 WHERE id=? AND user=?", (id, user)
                )
                self.changed(id, user)
                return
            if action == "respond":
                if not self.config.get("interactive"):
                    raise Forbidden
                if choice not in [a["id"] for a in json.loads(row["body"])["actions"]]:
                    raise Forbidden
                db.execute(
                    "INSERT INTO decisions VALUES(?,?,?,?,?,NULL)",
                    (id, rev, user, choice, self.clock()),
                )
                db.execute(
                    "UPDATE notices SET state='decided',updated=? WHERE id=?",
                    (self.clock(), id),
                )
                self.stop(id)
                self.changed(id)
            else:
                check(action in ("read", "acknowledged", "dismissed"))
                db.execute(
                    f"UPDATE recipients SET read=1,{action}=1 WHERE id=? AND user=?",
                    (id, user),
                )
                if action == "dismissed":
                    db.execute(
                        "DELETE FROM reminders WHERE id=? AND user=?", (id, user)
                    )
                if action == "dismissed":
                    self.stop(id, user)
                self.changed(id, user)

    def decisions(self, principal):
        with self.transaction() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT d.*,n.key,n.audience,n.expires FROM decisions d JOIN notices n USING(id)
              WHERE source=? AND result IS NULL""",
                    (principal["id"],),
                )
                if r["audience"] in principal["audiences"]
            ]

    def outcome(self, principal, id, result):
        check(
            result
            in ("executed", "rejected", "unknown", "ignored", "failed", "snoozed")
        )
        with self.transaction() as db:
            row = db.execute(
                "SELECT * FROM decisions JOIN notices USING(id) WHERE id=?", (id,)
            ).fetchone()
            if (
                not row
                or row["source"] != principal["id"]
                or row["audience"] not in principal["audiences"]
            ):
                raise Forbidden
            if row["result"] and row["result"] != result:
                raise Conflict
            db.execute("UPDATE decisions SET result=? WHERE id=?", (result, id))
            self.changed(id)

    def claim(self, dest):
        with self.transaction() as db:
            self.expire()
            route = self.config["routes"][dest]
            now = self.clock()
            for row in db.execute(
                """SELECT w.*,n.body,n.expires,n.audience,n.state AS status,n.revision AS current,
                r.dismissed,r.acknowledged FROM work w JOIN notices n USING(id)
                LEFT JOIN recipients r ON w.id=r.id AND w.user=r.user
                WHERE destination=? AND w.state='pending' AND due<=? ORDER BY seq""",
                (dest, now),
            ).fetchall():
                seq = row["seq"]
                user = row["user"]
                allowed = (
                    route["user"] == user
                    and row["audience"] in route["audiences"]
                    and row["audience"] in self.config["users"].get(user, [])
                )
                if row["op"] == "send":
                    allowed = (
                        allowed
                        and row["current"] == row["revision"]
                        and row["status"] == "active"
                        and row["dismissed"] == 0
                        and not (route.get("escalate_after") and row["acknowledged"])
                    )
                    if allowed:
                        mode = eligibility(
                            json.loads(row["body"]), route, self._settings(user), now
                        )
                        if mode == "delay":
                            db.execute(
                                "UPDATE work SET due=? WHERE seq=?", (now + 60, seq)
                            )
                            continue
                        allowed = mode == "send"
                        reminder = db.execute(
                            "SELECT due FROM reminders WHERE id=? AND user=?",
                            (row["id"], user),
                        ).fetchone()
                        if reminder and reminder[0] > now:
                            db.execute(
                                "UPDATE work SET due=? WHERE seq=?", (reminder[0], seq)
                            )
                            continue
                elif row["current"] != row["revision"]:
                    # Skip obsolete clears after a replacement was already sent.
                    allowed = (
                        allowed
                        and not db.execute(
                            """SELECT 1 FROM work WHERE id=? AND destination=?
                       AND seq>? AND op='send' AND attempts>0""",
                            (row["id"], dest, seq),
                        ).fetchone()
                    )
                if not allowed:
                    db.execute(
                        "UPDATE work SET state='skipped',updated=? WHERE seq=?",
                        (now, seq),
                    )
                    continue
                db.execute(
                    "UPDATE work SET state='sending',attempts=attempts+1,updated=? WHERE seq=?",
                    (now, seq),
                )
                return dict(row)

    def deliver(self, dest, send):
        job = self.claim(dest)
        if not job:
            return False
        try:
            outcome = send(self.config["routes"][dest], job, self.clock())
            check(outcome in ("accepted", "retry", "failed", "uncertain"))
        except Exception:  # noqa: BLE001 - a provider crash leaves delivery ambiguous
            outcome = "uncertain"
        with self.transaction() as db:
            now = self.clock()
            attempt = job["attempts"] + 1
            if outcome == "retry":
                outcome = "pending" if attempt < 6 else "failed"
            db.execute(
                "UPDATE work SET state=?,due=?,updated=? WHERE seq=?",
                (outcome, now + min(300, 5 * 2 ** (attempt - 1)), now, job["seq"]),
            )
        return True

    def exceptions(self):
        with self.transaction() as db:
            return [
                dict(row)
                for row in db.execute(
                    """SELECT seq,id,revision,destination,op,state,attempts,updated
               FROM work WHERE state IN ('uncertain','failed') ORDER BY updated LIMIT 250"""
                )
            ]

    def reconcile(self, seq, id, revision, observed):
        check(type(seq) is int and isinstance(id, str) and type(revision) is int)
        check(observed in ("accepted", "not-sent"))
        with self.transaction() as db:
            self.expire()
            # Only explicit proof of non-delivery permits another attempt.
            cursor = db.execute(
                """UPDATE work SET state=?,due=?,updated=?
                WHERE seq=? AND id=? AND revision=? AND state='uncertain'""",
                (
                    "accepted" if observed == "accepted" else "pending",
                    self.clock(),
                    self.clock(),
                    seq,
                    id,
                    revision,
                ),
            )
            if cursor.rowcount != 1:
                raise Conflict

    def metrics(self):
        with self.transaction() as db:
            self.expire()
            counts = dict(db.execute("SELECT name,total FROM counters"))
            counts.update(
                dict(db.execute("SELECT state,count(*) FROM work GROUP BY state"))
            )
            due = db.execute(
                "SELECT min(due) FROM work WHERE state='pending'"
            ).fetchone()[0]
            counts["queue_age_seconds"] = max(0, self.clock() - due) if due else 0
            return counts

    def prune(self):
        with self.transaction() as db:
            self.expire()
            now = self.clock()
            db.execute(
                """DELETE FROM work WHERE updated<? AND state NOT IN ('pending','sending')
                AND id NOT IN (SELECT id FROM notices WHERE state='active')""",
                (now - 7 * 86400,),
            )
            db.execute(
                "DELETE FROM push_queue WHERE id IN (SELECT id FROM notices WHERE state!='active')"
            )
            db.execute("DELETE FROM changes WHERE created<?", (now - 86400,))
            db.execute(
                """UPDATE notices SET body=NULL WHERE updated<? AND state!='active'
                AND id NOT IN (SELECT id FROM decisions WHERE result IS NULL)""",
                (now - 30 * 86400,),
            )
            db.execute(
                "DELETE FROM notices WHERE updated<? AND body IS NULL",
                (now - 90 * 86400,),
            )
