"""Opt-in delivery. Provider URLs and encryption keys never appear in logs or GET responses."""

import base64
import hashlib
import json
import re
from urllib.parse import urlsplit

from .policy import check, eligibility, Forbidden


def device_id(endpoint):
    return hashlib.sha256(endpoint.encode()).hexdigest()


def validate(subscription):
    from cryptography.hazmat.primitives.asymmetric.ec import (
        SECP256R1,
        EllipticCurvePublicKey,
    )

    check(isinstance(subscription, dict))
    endpoint = subscription["endpoint"]
    check(isinstance(endpoint, str) and len(endpoint) < 4096 and endpoint.isascii())
    url = urlsplit(endpoint)
    check(
        url.scheme == "https"
        and url.netloc == url.hostname
        and url.path.startswith("/")
        and not url.fragment
    )
    check(
        url.hostname
        in (
            "fcm.googleapis.com",
            "updates.push.services.mozilla.com",
            "web.push.apple.com",
            "wns2-bl2p.notify.windows.com",
        )
        or re.fullmatch(r"[a-z0-9-]+\.notify\.windows\.com", url.hostname)
    )
    keys = subscription["keys"]
    check(isinstance(keys, dict))

    def decode(k):
        value = keys[k]
        check(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value))
        return base64.urlsafe_b64decode(value + "===")

    check(len(decode("auth")) == 16)
    EllipticCurvePublicKey.from_encoded_point(SECP256R1(), decode("p256dh"))
    return {"endpoint": endpoint, "keys": {k: keys[k] for k in ("auth", "p256dh")}}


def registration(store, user, data):
    config = store.config.get("push", {})
    enabled = bool(
        config.get("audiences", {}).get(user)
        and config.get("public_key")
        and config.get("private_key")
        and config.get("subject")
    )
    with store.transaction() as db:
        if data is not None:
            if "remove" in data:
                check(isinstance(data["remove"], str))
                db.execute(
                    "DELETE FROM push_devices WHERE device=? AND user=?",
                    (data["remove"], user),
                )
            else:
                if not enabled:
                    raise Forbidden
                sub = validate(data["subscription"])
                device = device_id(sub["endpoint"])
                existing = db.execute(
                    "SELECT user FROM push_devices WHERE device=?", (device,)
                ).fetchone()
                if existing and existing[0] != user:
                    raise Forbidden
                check(
                    existing
                    or db.execute(
                        "SELECT count(*) FROM push_devices WHERE user=?", (user,)
                    ).fetchone()[0]
                    < 16
                )
                db.execute(
                    "INSERT OR REPLACE INTO push_devices VALUES(?,?,?,?)",
                    (device, user, json.dumps(sub), store.clock()),
                )
        return {
            "publicKey": config["public_key"] if enabled else None,
            "devices": [
                r[0]
                for r in db.execute(
                    "SELECT device FROM push_devices WHERE user=?", (user,)
                )
            ],
        }


def scheduled(prefs, now):
    due = now
    if "digest" in prefs:
        due = now // 86400 * 86400 + 60 * prefs["digest"]
        if due <= now:
            due += 86400
    return due


def enqueue(store, user, id, rev, body):
    config = store.config.get("push")
    if not config:
        return
    prefs = store._settings(user)
    route = {"channel": "push", "audiences": config.get("audiences", {}).get(user, [])}
    if eligibility(body, route, prefs, store.clock()) == "skip":
        return
    due = scheduled(prefs, store.clock())
    store.db.execute(
        "INSERT OR REPLACE INTO push_queue SELECT device,?,?,? FROM push_devices WHERE user=?",
        (id, rev, due, user),
    )


def deliver(config, sub, count, ttl):
    import requests
    from pywebpush import webpush, WebPushException

    class NoRedirect(requests.Session):
        def request(self, *args, **kwargs):
            return super().request(*args, **{**kwargs, "allow_redirects": False})

    with NoRedirect() as client:
        try:
            response = webpush(
                subscription_info=validate(sub),
                data=json.dumps({"count": count}),
                vapid_private_key=config["private_key"],
                vapid_claims={"sub": config["subject"]},
                timeout=6,
                ttl=ttl,
                requests_session=client,
            )
            return response.status_code
        except WebPushException as error:
            return getattr(error.response, "status_code", 0)


def flush(store, send=deliver):
    now = store.clock()
    with store.transaction() as db:
        store.wake()
        devices = db.execute(
            "SELECT DISTINCT device FROM push_queue WHERE due<=?", (now,)
        ).fetchall()
    config = store.config.get("push", {})
    for (device,) in devices:
        batch = []
        with store.transaction() as db:
            now = store.clock()
            entry = db.execute(
                "SELECT user,subscription FROM push_devices WHERE device=?", (device,)
            ).fetchone()
            if not entry:
                continue
            user, sub = entry
            route = {
                "channel": "push",
                "audiences": config.get("audiences", {}).get(user, []),
            }
            for row in db.execute(
                """SELECT n.*,r.dismissed,r.read FROM push_queue q
                JOIN notices n USING(id,revision) JOIN recipients r USING(id)
                WHERE q.device=? AND r.user=? AND q.due<=?""",
                (device, user, now),
            ).fetchall():
                key = (device, row["id"])
                allowed = (
                    row["state"] == "active"
                    and not row["dismissed"]
                    and not row["read"]
                    and row["expires"] > now
                    and row["audience"] in store.config["users"].get(user, [])
                )
                mode = (
                    eligibility(
                        json.loads(row["body"]), route, store._settings(user), now
                    )
                    if allowed
                    else "skip"
                )
                if mode == "delay":
                    db.execute(
                        "UPDATE push_queue SET due=? WHERE device=? AND id=?",
                        (now + 60, *key),
                    )
                    continue
                db.execute("DELETE FROM push_queue WHERE device=? AND id=?", key)
                if mode == "send":
                    batch.append(row["expires"])
        if batch:
            try:
                status = send(
                    config,
                    json.loads(sub),
                    len(batch),
                    max(0, min(3600, int(min(batch) - now))),
                )
            except Exception:
                status = 0
            with store.transaction() as db:
                if status in (404, 410):
                    db.execute(
                        "DELETE FROM push_devices WHERE device=? AND subscription=?",
                        (device, sub),
                    )
                store.count("push_accepted" if 200 <= status < 300 else "push_failed")
