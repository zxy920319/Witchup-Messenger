from datetime import UTC, datetime, timedelta

from examples.assistant import recommendation, simulate_home
from examples.calendar_bridge import terminate
from messenger.policy import Conflict, Forbidden
from test.test_store import Fixture, notice


class LiveCriteria(Fixture):
    def test_quiet_exception_does_not_override_privacy_or_opt_out(self):
        quiet = {
            "zone": "Europe/London",
            "start": "18:00",
            "end": "08:00",
            "except_priorities": ["high"],
        }
        self.store.settings("alex", {"quiet": quiet, "channels": ["phone", "mirror"]})
        self.submit()
        high = self.submit(key="urgent", priority="high", audience="private")
        self.assertEqual(self.store.claim("mobile")["id"], high)
        self.assertIsNone(self.store.claim("hall"))
        self.assertIsNone(self.store.claim("wake"))
        with self.assertRaises(ValueError):
            self.store.settings(
                "alex", {"quiet": {**quiet, "except_priorities": ["all"]}}
            )

    def test_service_recovery_without_calendar_or_shared_personal_data(self):
        home = self.config["credentials"]["demo-home"]
        alert = notice(source=home["id"], type="service.outage", key="health/service/1")
        id = self.store.submit(home, alert)["id"]
        self.store.deliver("hall", lambda *_: "accepted")
        self.store.db.close()
        self.store = self.open()
        screen = self.config["routes"]["hall"]
        self.assertEqual(self.store.inbox("alex", device=screen)[0]["id"], id)
        self.store.submit(home, terminate(alert, 2, "resolve"))
        self.assertEqual(self.store.claim("hall")["op"], "clear")
        self.assertEqual(self.store.inbox("alex", device=screen), [])
        self.assertFalse(self.store.claim("mobile"))

    def test_closed_window_withdraws_and_responses_do_not_replay(self):
        self.config["interactive"] = True
        origin = {"id": "assistant", "audiences": ["household"]}
        req = recommendation("2026-12-15T20:00:00Z")
        id = self.store.submit(origin, req)["id"]
        self.store.submit(origin, terminate(req, 2, "resolve"))
        for user in ("alex", "sam"):
            self.assertFalse(self.store.inbox(user))
            with self.assertRaises(Conflict):
                self.store.act(user, id, 1, "respond", "pause")
        self.assertFalse(self.store.decisions(origin))

    def test_fake_home_response_matrix(self):
        self.config["interactive"] = True
        origin = {"id": "assistant", "audiences": ["household"]}
        now = datetime.fromtimestamp(self.now, UTC)
        for n, (choice, result, expected) in enumerate(
            [
                ("later", "timeout", "snoozed"),
                ("ignore", "success", "ignored"),
                ("pause", "failure", "failed"),
                ("pause", "timeout", "unknown"),
                ("pause", "success", "executed"),
            ]
        ):
            req = recommendation("2026-12-15T20:00:00Z")
            req["key"] += f"/{n}"
            id = self.store.submit(origin, req)["id"]
            with self.assertRaises(Forbidden):
                self.store.act("visitor", id, 1, "respond", choice)
            self.store.act("sam", id, 1, "respond", choice)
            with self.assertRaises(Conflict):
                self.store.act("alex", id, 1, "respond", choice)
            (decision,) = self.store.decisions(origin)
            self.assertEqual(
                simulate_home(
                    req,
                    decision,
                    now + timedelta(days=1),
                    window_open=True,
                    authorized=True,
                ),
                "rejected",
            )
            response = simulate_home(
                req,
                decision,
                now,
                window_open=True,
                authorized=True,
                fake_result=result,
            )
            self.assertEqual(response, expected)
            self.store.outcome(origin, id, response)
            for user in ("alex", "sam"):
                self.assertFalse(self.store.inbox(user))
                item = next(i for i in self.store.inbox(user, True) if i["id"] == id)
                self.assertEqual(item["outcome"], expected)
