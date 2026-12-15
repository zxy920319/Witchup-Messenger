"""Authenticated invalidation cursors. No browser ever gets a broker credential."""

from threading import Condition
from uuid import uuid4


class Gateway:
    def __init__(self, users):
        self.changed = Condition()
        self.cursors = {
            u: {k: uuid4().hex for k in ("board", "notices")} for u in users
        }

    def signal(self, user, kind):
        with self.changed:
            self.cursors[user][kind] = uuid4().hex
            self.changed.notify_all()

    def wait(self, user, previous, timeout=3.5):
        with self.changed:

            def cursor():
                c = self.cursors[user]
                return c["board"] + c["notices"]

            if previous == cursor():
                self.changed.wait_for(lambda: cursor() != previous, timeout)
            return self.cursors[user].copy()

    def connect(self, client):
        topics = {
            f"witchup/v1/users/{u}/{k}": (u, k)
            for u, parts in self.cursors.items()
            for k in parts
        }

        def subscribe(c, userdata, flags, reason, properties):
            if reason.is_failure:
                return
            c.subscribe([(k, 1) for k in topics])

        def ready(c, userdata, mid, reasons, properties):
            for user, kind in topics.values():
                self.signal(user, kind)

        def received(c, userdata, msg):
            if msg.topic in topics:
                self.signal(*topics[msg.topic])

        client.on_connect = subscribe
        client.on_subscribe = ready
        client.on_message = received


def flush_board(store, client):
    with store.transaction() as db:
        row = db.execute(
            "SELECT user,revision FROM board_changes WHERE pending=1 ORDER BY revision LIMIT 1"
        ).fetchone()
    if not row:
        return False
    user, rev = row
    if not client.send(
        f"witchup/v1/users/{user}/board", '{"revision":' + str(rev) + "}", retain=False
    ):
        return False
    with store.transaction() as db:
        db.execute(
            "UPDATE board_changes SET pending=0 WHERE user=? AND revision=?",
            (user, rev),
        )
    return True
