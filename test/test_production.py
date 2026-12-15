import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from messenger.policy import eligibility
from production import senders


class Handoff(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = SimpleNamespace(
            state={"session_version": 1},
            save=lambda: None,
            ha=SimpleNamespace(session=None),
            reminder_message=lambda d: "collection",
            plan=AsyncMock(return_value={"message": "walk"}),
        )
        self.now = datetime(2026, 12, 16, 7, 30, tzinfo=UTC)

    @patch.object(senders, "submit", side_effect=[TimeoutError(), "id"])
    async def test_walk_retry(self, post):
        for i in [0, 1, 2, 31]:
            await senders.dog(self.home, self.now + timedelta(minutes=i))
        self.assertEqual(post.await_count, 2)
        self.assertEqual(post.await_args_list[0], post.await_args_list[1])
        self.assertEqual(self.home.plan.await_count, 1)
        self.assertEqual(post.await_args.args[1]["expires_at"], "2026-12-16T08:00:00Z")

    @patch.object(senders, "submit", return_value="id")
    async def test_waste(self, post):
        for kinds in [["a"], ["a"], ["b"], [], [], ["a"]]:
            await senders.waste(
                self.home, self.now, "2026-12-17" if kinds else None, kinds
            )
        calls = [c.args[1] for c in post.await_args_list]
        self.assertEqual([x["revision"] for x in calls], [1, 2, 3, 4])
        self.assertEqual(calls[2]["operation"], "cancel")
        await senders.waste(self.home, self.now + timedelta(days=1), None, [])
        self.assertEqual(post.await_count, 4)

    @patch.object(senders, "submit")
    async def test_legacy_partial(self, post):
        self.home.state = {
            "delivery": {"date": "2026-12-16", "phone": "sent"},
            "reminders": ["2026-12-17"],
        }
        await senders.dog(self.home, self.now)
        await senders.waste(self.home, self.now, "2026-12-17", ["a"])
        post.assert_not_awaited()

    @patch.object(senders, "submit", return_value="id")
    async def test_walk_resolution(self, post):
        await senders.dog(self.home, self.now)
        self.home.state["walk_records"] = {"trip": {"returned_date": "2026-12-16"}}
        await senders.dog(self.home, self.now)
        await senders.dog(self.home, self.now)
        self.assertEqual(post.await_count, 2)
        self.assertEqual(post.await_args.args[1]["operation"], "resolve")

    def test_isolation(self):
        route = {
            "sources": ["witchup-home"],
            "types": ["dog-walk.plan"],
            "channel": "phone",
            "audiences": ["household"],
        }
        body = {
            "source": "witchup-home",
            "type": "dog-walk.plan",
            "priority": "normal",
            "audience": "household",
        }
        self.assertEqual(eligibility(body, route, {}, 0), "send")
        for change in (
            {"source": "witchup-hub"},
            {"type": "waste-watch.collection.reminder"},
        ):
            self.assertEqual(eligibility(body | change, route, {}, 0), "skip")
