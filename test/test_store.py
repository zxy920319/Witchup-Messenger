import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from messenger.api import server
from messenger.delivery import request_for
from messenger.policy import Conflict, Forbidden
from messenger.store import Store


def notice(**fields):
    return {
        "version": 1,
        "source": "witchup-hub",
        "type": "waste-watch.collection.reminder",
        "audience": "household",
        "key": "calendar/42/day/slot1",
        "revision": 1,
        "priority": "normal",
        "title": "Recycling tomorrow",
        "message": "Put out the green bin.",
        "expires_at": "2026-12-16T00:00:00Z",
        "actions": [],
        **fields,
    }


def terminal(operation="cancel", rev=2):
    return {
        k: v
        for k, v in notice(operation=operation, revision=rev).items()
        if k in {"version", "source", "key", "audience", "operation", "revision"}
    }


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = datetime(2026, 12, 15, 19, tzinfo=UTC).timestamp()
        self.config = json.loads(Path("examples/lab.json").read_text())
        self.hub = self.config["credentials"]["demo-hub"]
        self.store = self.open()

    def open(self, name="test.sqlite"):
        store = Store(self.root / name, self.config, lambda: self.now)
        self.addCleanup(store.db.close)
        return store

    def submit(self, **fields):
        return self.store.submit(self.hub, notice(**fields))["id"]


class Persistence(Fixture):
    def test_receipt_concurrency_revision_and_restore(self):
        with ThreadPoolExecutor(5) as pool:
            ids = list(pool.map(lambda _: self.submit(), range(20)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(self.store.metrics()["duplicates"], 19)
        self.assertEqual(self.store.metrics()["pending"], 4)
        with self.assertRaises(Conflict):
            self.submit(title="changed")
        self.store.backup(self.root / "restore")
        recovered = self.open("restore")
        self.assertEqual(recovered.submit(self.hub, notice())["id"], ids[0])
        self.assertEqual(recovered.metrics()["pending"], 4)
        self.assertNotEqual(self.submit(key="calendar/42/day/slot2"), ids[0])

    def test_rollback(self):
        self.store.db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON work BEGIN SELECT RAISE(ABORT,'offline'); END"
        )
        import sqlite3

        with self.assertRaises(sqlite3.IntegrityError):
            self.submit()
        for table in ("notices", "recipients", "work", "changes"):
            self.assertEqual(
                self.store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0
            )

    def test_cancel_before_first_and_retention(self):
        receipt = self.store.submit(self.hub, terminal())
        with self.assertRaises(Conflict):
            self.submit()
        self.assertEqual(self.store.inbox("alex"), [])
        self.now += 31 * 86400
        self.store.prune()
        self.assertEqual(self.store.submit(self.hub, terminal()), receipt)
        self.assertEqual(self.store.metrics()["duplicates"], 1)

    def test_expiry_and_history(self):
        self.submit()
        self.now += 18000
        self.assertEqual(self.store.inbox("alex"), [])
        self.assertEqual(self.store.inbox("alex", True)[0]["state"], "expired")
        self.assertIsNone(self.store.claim("mobile"))
        self.now += 31 * 86400
        self.store.prune()
        self.assertEqual(self.store.inbox("alex", True), [])
        self.submit()
        self.assertEqual(self.store.metrics()["duplicates"], 1)

    def test_validate(self):
        for fields in (
            {"revision": True},
            {"priority": "urgent"},
            {"actions": [{}]},
            {"expires_at": "2026-12-16"},
            {"key": ""},
            {"url": "https://example.org"},
        ):
            with self.assertRaises(ValueError):
                self.submit(**fields)
        for fields in ({"source": "fake"}, {"audience": "other"}):
            with self.assertRaises(Forbidden):
                self.submit(**fields)


class Delivery(Fixture):
    def test_independent_retries_and_clear(self):
        id = self.submit()
        calls = []

        def accept(route, job, now):
            calls.append((route["channel"], job["op"]))
            return "accepted"

        for dest in ("hall", "rp5"):
            self.store.deliver(dest, accept)
        for dest in ("mobile", "wake"):
            self.store.deliver(dest, lambda *_: "retry")
        self.assertIsNone(self.store.claim("mobile"))
        self.now += 5
        self.store.deliver("mobile", accept)
        self.store.act("alex", id, 1, "dismissed")
        self.assertEqual(self.store.inbox("alex"), [])
        self.assertEqual(len(self.store.inbox("sam")), 1)
        for dest in self.config["routes"]:
            self.store.deliver(dest, accept)
        self.assertCountEqual(
            calls,
            [
                ("mirror", "send"),
                ("ha", "send"),
                ("phone", "send"),
                ("mirror", "clear"),
                ("phone", "clear"),
            ],
        )
        self.assertEqual(self.store.inbox("sam")[0]["acknowledged"], 0)

    def test_ambiguous_restart(self):
        self.submit()
        self.store.claim("mobile")
        self.store.db.close()
        store = self.open()
        self.assertIsNone(store.claim("mobile"))
        self.assertEqual(store.metrics()["uncertain"], 1)
        self.assertIsNotNone(store.claim("hall"))

    def test_quiet_and_ack(self):
        self.config["routes"]["mobile"]["escalate_after"] = 30
        id = self.submit()
        self.store.settings(
            "alex",
            {"quiet": {"zone": "Europe/London", "start": "19:00", "end": "08:00"}},
        )
        self.assertIsNone(self.store.claim("hall"))
        self.store.act("alex", id, 1, "acknowledged")
        self.store.settings("alex", {"channels": ["phone"]})
        self.now += 61
        self.assertIsNone(self.store.claim("mobile"))
        self.assertIsNone(self.store.claim("hall"))
        self.assertIsNotNone(self.store.claim("rp5"))

    def test_privacy_and_stable_provider_id(self):
        self.submit(audience="private")
        self.assertEqual(self.store.inbox("sam"), [])
        self.assertIsNone(self.store.claim("hall"))
        job = self.store.claim("mobile")
        route = dict(
            self.config["routes"]["mobile"],
            url="https://ha.example",
            service="mobile_app",
            token="demo",
        )
        request = request_for(route, job, self.now)
        payload = json.loads(request.data)
        self.assertEqual(payload["data"]["ttl"], 18000)
        self.assertEqual(payload["data"]["tag"], "witchup_" + job["id"])
        self.assertNotIn("key", payload)

    def test_resolution_stops_retries(self):
        self.submit()
        self.store.deliver("mobile", lambda *_: "retry")
        self.store.submit(self.hub, terminal("resolve"))
        self.now += 60
        self.assertIsNone(self.store.claim("mobile"))
        self.assertFalse(self.store.inbox("sam"))

    def test_action_race_and_origin(self):
        id = self.submit(
            actions=[
                {"id": "ignore", "label": "Ignore"},
                {"id": "pause", "label": "Pause"},
            ]
        )
        with self.assertRaises(Forbidden):
            self.store.act("sam", id, 1, "respond", "pause")
        self.config["interactive"] = True
        with self.assertRaises(Forbidden):
            self.store.act("sam", id, 1, "respond", "invalid")

        def respond(user):
            try:
                self.store.act(user, id, 1, "respond", "pause")
            except Conflict:
                return False
            return True

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(respond, ["alex", "sam"])), 1)
        self.assertEqual(len(self.store.decisions(self.hub)), 1)
        home = self.config["credentials"]["demo-home"]
        self.assertEqual(self.store.decisions(home), [])
        with self.assertRaises(Forbidden):
            self.store.outcome(home, id, "executed")
        self.store.outcome(self.hub, id, "rejected")
        self.assertEqual(self.store.decisions(self.hub), [])
        self.assertFalse(self.store.inbox("sam"))


class HTTP(Fixture):
    def test_scopes(self):
        http = server(self.store, ("127.0.0.1", 0))
        thread = threading.Thread(target=http.serve_forever)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(http.shutdown)

        def api(key, path, data=None):
            req = Request(
                f"http://127.0.0.1:{http.server_port}/v1/" + path,
                json.dumps(data).encode() if data is not None else None,
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer demo-" + key,
                },
            )
            try:
                with urlopen(req, timeout=3) as r:
                    return json.load(r)
            except HTTPError as error:
                error.close()
                return error.code

        self.assertEqual(api("bad", "active"), 403)
        self.assertEqual(api("alex", "notices", notice()), 403)
        self.assertEqual(api("hub", "notices", notice(source="someone")), 403)
        id = api("hub", "notices", notice())["id"]
        self.assertEqual(api("hub", "notices", notice(title="updated")), 409)
        self.assertEqual(api("screen", "history"), 403)
        self.assertEqual(api("screen", "active")[0]["id"], id)
        self.assertEqual(
            api("alex", "state", {"action": "dismissed", "id": id, "revision": 1}),
            {"ok": True},
        )
        self.assertEqual(api("screen", "active"), [])
        self.assertEqual(api("sam", "active")[0]["id"], id)
        self.assertEqual(api("ops", "metrics")["pending"], 1)
        self.config["paused"] = True
        self.assertEqual(api("hub", "notices", notice()), 503)
        self.assertEqual(api("ops", "metrics")["pending"], 1)
