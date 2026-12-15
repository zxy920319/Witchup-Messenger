from datetime import UTC, date, datetime, timedelta

from examples.assistant import recommendation, simulate_home
from examples.calendar_bridge import Outbox, terminate, waste
from test.test_store import Fixture, notice


class Scenarios(Fixture):
    def setUp(self):
        super().setUp()
        self.outbox = self.bridge()
        self.when = datetime.fromtimestamp(self.now, UTC)

    def bridge(self):
        box = Outbox(self.root / "hub.sqlite")
        self.addCleanup(box.db.close)
        return box

    def send(self, body):
        return self.store.submit(self.hub, body)

    def test_calendar_restart_midnight(self):
        day = date(2026, 12, 16)
        due, body = waste(day, ["recycling"])
        self.outbox.schedule(due, body)
        self.assertFalse(self.outbox.tick(self.when, self.send))
        self.outbox.schedule(due, body, "messenger")
        self.assertFalse(self.outbox.tick(self.when - timedelta(seconds=1), self.send))

        def lost_receipt(payload):
            self.send(payload)
            raise TimeoutError

        self.assertEqual(self.outbox.tick(self.when, lost_receipt)[0][1], "retry")
        self.outbox.db.close()
        self.store.db.close()
        self.store = self.open()
        restored = self.bridge()
        self.assertEqual(restored.tick(self.when, self.send)[0][1], "accepted")
        self.assertFalse(restored.tick(self.when, self.send))
        calls = []

        def record(route, job, now):
            calls.append((route["channel"], job["op"]))
            return "accepted"

        for dest in self.config["routes"]:
            self.store.deliver(dest, record)
        self.assertEqual(calls.count(("mirror", "send")), 1)
        self.assertEqual(calls.count(("phone", "send")), 1)
        self.assertEqual(len(self.store.inbox("alex")), 1)
        self.now += 5 * 3600
        self.assertFalse(self.store.inbox("alex"))
        for dest in self.config["routes"]:
            self.store.deliver(dest, record)
        self.assertIn(("mirror", "clear"), calls)
        self.assertIn(("phone", "clear"), calls)
        self.assertEqual(
            restored.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1
        )

    def test_edits_and_cancellation_during_downtime(self):
        due, old = waste(date(2026, 12, 16), ["mixed"])
        self.outbox.schedule(due, old, "messenger")
        self.outbox.tick(self.when, self.send)
        _, new = waste(date(2026, 12, 16), ["organic"], slot="replaced")
        self.outbox.replace(old, due, new, self.when)

        def offline(_):
            raise ConnectionError

        self.assertEqual(len(self.outbox.tick(self.when, offline)), 1)
        self.outbox.tick(self.when, self.send)
        self.assertEqual([x["key"] for x in self.store.inbox("alex")], [new["key"]])
        self.outbox.schedule(self.when, terminate(new, 2), "messenger")
        with self.assertRaises(ValueError):
            self.outbox.schedule(self.when, new, "messenger")

    def test_clock_changes_and_exhaustion(self):
        for day, hour in [
            (date(2026, 3, 29), 19),
            (date(2026, 3, 30), 18),
            (date(2026, 10, 25), 18),
            (date(2026, 10, 26), 19),
        ]:
            due, body = waste(day, ["mixed"])
            self.assertEqual(due.astimezone(UTC).hour, hour)
            self.assertEqual(
                datetime.fromisoformat(body["expires_at"]) - due, timedelta(hours=5)
            )
        self.assertIsNone(waste(day, []))
        with self.assertRaises(LookupError):
            waste(day, None)

    def test_walk(self):
        body = notice(type="dog-walk.reminder")
        self.outbox.schedule(self.when, body, "messenger")
        self.assertEqual(self.outbox.tick(self.when, self.send)[0][1], "unknown")
        self.assertFalse(self.store.inbox("alex"))
        self.outbox.tick(self.when, self.send, lambda _: False)
        item = self.store.inbox("alex")[0]
        self.store.act("alex", item["id"], 1, "dismissed")
        self.assertTrue(self.store.inbox("sam"))
        self.outbox.tick(self.when, self.send, lambda _: True)
        self.assertFalse(self.store.inbox("sam"))
        self.assertEqual(self.store.inbox("sam", True)[0]["state"], "resolved")
        self.outbox.schedule(
            self.when, notice(type="dog-walk.reminder", key="walk2"), "messenger"
        )
        self.outbox.tick(self.when, self.send, lambda _: True)
        self.assertFalse(self.store.inbox("alex"))

    def test_recommendation(self):
        self.config["interactive"] = True
        origin = {"id": "assistant", "audiences": ["household"]}
        body = recommendation("2026-12-15T20:00:00Z")
        id = self.store.submit(origin, body)["id"]
        self.store.act("sam", id, 1, "respond", "pause")
        decision = self.store.decisions(origin)[0]
        for opened, authorized, expected in [
            (False, True, "rejected"),
            (True, False, "rejected"),
            (True, True, "unknown"),
        ]:
            result = simulate_home(
                body, decision, self.when, window_open=opened, authorized=authorized
            )
            self.assertEqual(result, expected)
        self.store.outcome(origin, id, result)
        self.assertFalse(self.store.decisions(origin))
