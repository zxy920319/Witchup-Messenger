import json
import threading

from messenger.delivery import request_for
from messenger.policy import Conflict
from test.test_store import Fixture, terminal


class Recovery(Fixture):
    def test_backup_rollback_with_disconnected_provider(self):
        id = self.submit()
        started = threading.Event()
        resume = threading.Event()

        def paused(*_):
            started.set()
            resume.wait(5)
            return "retry"

        worker = threading.Thread(target=self.store.deliver, args=("rp5", paused))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(resume.set)
        self.assertTrue(started.wait(2))
        for dest in ("mobile", "hall"):
            self.store.deliver(dest, lambda *_: "accepted")
        self.store.backup(self.root / "backup")
        resume.set()
        worker.join()
        # Restore the pre-cutover image, then account for the in-flight provider.
        restored = self.open("backup")
        self.assertFalse(restored.claim("mobile"))
        self.assertFalse(restored.claim("hall"))
        self.assertFalse(restored.claim("rp5"))
        (exception,) = restored.exceptions()
        self.assertNotIn("body", exception)
        with self.assertRaises(Conflict):
            restored.reconcile(exception["seq"], id, 2, "not-sent")
        restored.reconcile(exception["seq"], id, 1, "not-sent")
        self.assertEqual(restored.claim("rp5")["id"], id)
        with self.assertRaises(Conflict):
            restored.reconcile(exception["seq"], id, 1, "not-sent")

    def test_cancel_during_inflight_delivery(self):
        self.submit()

        def cancel(*_):
            self.store.submit(self.hub, terminal())
            return "accepted"

        self.store.deliver("rp5", cancel)
        job = self.store.claim("rp5")
        self.assertEqual(job["op"], "clear")
        route = dict(
            self.config["routes"]["rp5"], url="https://ha.example", token="demo"
        )
        req = request_for(route, job, self.now)
        self.assertTrue(req.full_url.endswith("/persistent_notification/dismiss"))
        self.assertEqual(
            json.loads(req.data), {"notification_id": "witchup_" + job["id"]}
        )

    def test_failure_cap(self):
        self.submit()
        for attempt in range(6):
            self.assertTrue(self.store.deliver("hall", lambda *_: "retry"))
            self.assertFalse(self.store.deliver("hall", lambda *_: "retry"))
            self.now += 5 * 2**attempt
        self.assertEqual(self.store.metrics()["failed"], 1)
        self.assertEqual(self.store.exceptions()[0]["attempts"], 6)

    def test_old_clear_does_not_remove_new_revision(self):
        self.submit()
        self.store.deliver("mobile", lambda *_: "accepted")
        self.submit(revision=2, message="Changed")
        self.store.deliver("mobile", lambda *_: "retry")
        self.store.deliver("mobile", lambda *_: "accepted")
        self.now += 10
        self.assertIsNone(self.store.claim("mobile"))

    def test_filters_and_desktop_privacy(self):
        self.submit()
        self.submit(audience="private")
        self.store.settings("alex", {"sources": ["other"]})
        self.assertIsNone(self.store.claim("mobile"))
        self.store.settings("alex", {"types": []})
        self.assertIsNone(self.store.claim("hall"))
        self.store.settings("alex", {"priorities": ["high"]})
        self.assertIsNone(self.store.claim("wake"))
        device = {"user": "alex", "channel": "desktop", "audiences": ["household"]}
        self.store.settings("alex", {"channels": ["desktop"]})
        (allowed,) = self.store.inbox("alex", device=device)
        self.assertEqual(
            set(allowed), {"id", "revision", "title", "message", "expires_at"}
        )

    def test_expired_decision_and_late_response(self):
        self.config["interactive"] = True
        id = self.submit(actions=[{"id": "ignore", "label": "Ignore"}])
        self.now += 18001
        with self.assertRaises(Conflict):
            self.store.act("alex", id, 1, "respond", "ignore")
        self.assertEqual(self.store.decisions(self.hub), [])
