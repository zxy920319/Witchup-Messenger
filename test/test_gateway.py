import unittest
from unittest.mock import Mock

from messenger.gateway import Gateway, flush_board
from messenger.store import Store


class GatewayTests(unittest.TestCase):
    def test_isolation(self):
        g = Gateway(["owner", "second"])
        client = Mock()
        g.connect(client)
        old = g.wait("owner", "")
        other = g.wait("second", "")
        client.on_message(client, None, Mock(topic="witchup/v1/users/owner/notices"))
        cursor = g.wait("owner", old["board"] + old["notices"])
        self.assertEqual(cursor["board"], old["board"])
        self.assertNotEqual(cursor["notices"], old["notices"])
        self.assertEqual(other, g.wait("second", ""))

    def test_coalescing(self):
        store = Store(
            ":memory:",
            {
                "credentials": {},
                "users": {"owner": ["household"]},
                "routes": {},
                "gateway": True,
            },
        )
        self.addCleanup(store.db.close)
        with store.transaction() as db:
            db.execute("INSERT INTO board_changes VALUES('owner',1,1)")

        def publish(topic, data, retain):
            self.assertFalse(retain)
            self.assertEqual(topic, "witchup/v1/users/owner/board")
            with store.transaction() as db:
                db.execute("UPDATE board_changes SET revision=2")
            return True

        client = Mock()
        client.send.side_effect = publish
        self.assertTrue(flush_board(store, client))
        client.send.side_effect = None
        client.send.return_value = False
        self.assertFalse(flush_board(store, client))
        client.send.return_value = True
        self.assertTrue(flush_board(store, client))
        self.assertFalse(flush_board(store, client))
