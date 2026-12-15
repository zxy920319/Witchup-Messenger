from datetime import date

from deploy.backup import backup
from examples.calendar_bridge import Outbox, maintenance, waste
from examples.cutover import Attempt, Simulation, reconcile
from test.test_store import Fixture


class Cutover(Fixture):
    def test_calendar_correction_and_maintenance(self):
        box = Outbox(":memory:")
        self.addCleanup(box.db.close)
        first, old = waste(date(2026, 12, 16), ["mixed"])
        later, new = waste(date(2026, 12, 17), ["organic"])
        send = lambda item: self.store.submit(self.hub, item)
        box.schedule(first, old, "messenger")
        box.replace(old, later, new, first)
        box.tick(first, send)
        self.assertFalse(self.store.inbox("alex"))
        self.now = later.timestamp()
        box.tick(later, send)
        self.assertEqual(self.store.inbox("alex")[0]["key"], new["key"])
        self.now += 5 * 3600
        self.assertFalse(self.store.inbox("alex"))
        day = date(2026, 12, 18)
        with self.assertRaises(LookupError):
            waste(day, None)
        self.store.submit(self.config["credentials"]["demo-home"], maintenance(day))
        (alert,) = self.store.inbox("alex")
        self.assertEqual(alert["type"], "waste-watch.calendar.exhausted")

    def test_single_sender_partial_rollback(self):
        for source in ("waste", "walk"):
            sim = Simulation()
            eligible = {(source, d) for d in ("mirror", "phone", "ha")}
            accepted = []

            def provider(key, dest, sim=sim, accepted=accepted):
                if sim.active == "messenger" and dest == "phone":
                    return "failed"
                if dest == "ha":
                    raise TimeoutError
                accepted.append((key, dest))
                return "accepted"

            with self.assertRaises(ValueError):
                sim.resume("messenger")
            sim.pause()
            sim.resume("messenger")
            with self.assertRaises(RuntimeError):
                sim.dispatch("legacy", eligible, provider)
            result = sim.dispatch("messenger", eligible, provider)
            self.assertEqual(result["resume"], {(source, "phone")})
            sim.pause()
            sim.resume("legacy")
            final = sim.dispatch("legacy", eligible, provider)
            self.assertEqual(final["hold"], {(source, "ha")})
            self.assertEqual(accepted, [(source, "mirror"), (source, "phone")])

    def test_partial_and_unknown(self):
        plan = reconcile(
            [("today", "mirror"), ("today", "phone"), ("next", "phone")],
            [
                Attempt("today", "mirror", "accepted"),
                Attempt("today", "phone", "uncertain"),
                Attempt("next", "phone", "failed"),
            ],
        )
        self.assertEqual(plan["resume"], {("next", "phone")})
        self.assertEqual(plan["hold"], {("today", "phone")})
        self.assertEqual(plan["sent"], {("today", "mirror")})

    def test_snapshot_without_worker(self):
        self.submit()
        self.store.claim("mobile")
        backup(self.root / "test.sqlite", self.root / "copy")
        with self.assertRaises(FileExistsError):
            backup(self.root / "test.sqlite", self.root / "copy")
        self.assertEqual(self.store.metrics()["sending"], 1)
        self.assertEqual(self.open("copy").metrics()["uncertain"], 1)
