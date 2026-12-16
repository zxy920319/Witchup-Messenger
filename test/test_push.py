import base64
import os
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    PrivateFormat,
    NoEncryption,
)
import requests
from messenger.push import registration, flush, deliver
from messenger.policy import Forbidden, Conflict
from test.test_store import Fixture


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


class WebPush(Fixture):
    def setUp(self):
        super().setUp()
        private = ec.generate_private_key(ec.SECP256R1())
        key = self.root / "key.pem"
        key.write_bytes(
            private.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        )

        def raw(k):
            return b64(
                k.public_key().public_bytes(
                    Encoding.X962, PublicFormat.UncompressedPoint
                )
            )

        self.config["push"] = {
            "private_key": str(key),
            "public_key": raw(private),
            "subject": "mailto:test@example.invalid",
            "audiences": {"alex": ["household"]},
        }
        self.sub = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/fixture",
            "keys": {
                "auth": b64(os.urandom(16)),
                "p256dh": raw(ec.generate_private_key(ec.SECP256R1())),
            },
        }

    def enable(self):
        return registration(self.store, "alex", {"subscription": self.sub})["devices"][
            0
        ]

    def test_signed_encrypted_request_without_external_delivery(self):
        response = requests.Response()
        response.status_code = 201
        with patch.object(requests.Session, "send", return_value=response) as send:
            self.assertEqual(deliver(self.config["push"], self.sub, 3, 200), 201)
            req = send.call_args.args[0]
            self.assertIn("Authorization", req.headers)
            self.assertNotIn(b'"count"', req.body)
            self.assertFalse(send.call_args.kwargs["allow_redirects"])

    def test_private_and_optional(self):
        self.submit()
        sent = []
        flush(self.store, lambda *args: sent.append(args))
        self.assertFalse(sent)
        with self.assertRaises(Forbidden):
            registration(self.store, "sam", {"subscription": self.sub})
        for url in [
            "https://127.0.0.1/",
            "https://fcm.googleapis.com@localhost/test",
            "http://fcm.googleapis.com/foo",
        ]:
            with self.assertRaises(ValueError):
                registration(
                    self.store, "alex", {"subscription": dict(self.sub, endpoint=url)}
                )
        device = self.enable()
        self.assertNotIn("endpoint", str(registration(self.store, "alex", None)))
        self.submit(key="new")
        registration(self.store, "alex", {"remove": device})
        flush(self.store, lambda *args: sent.append(args))
        self.assertFalse(sent)

    def test_digest_and_expired_subscription(self):
        self.enable()
        self.store.settings("alex", {"digest": 19 * 60 + 2})
        for i in ("one", "two"):
            self.submit(key=i)
        sent = []

        def sender(config, sub, n, ttl):
            sent.append(n)
            return 410

        flush(self.store, sender)
        self.assertFalse(sent)
        self.now += 121
        flush(self.store, sender)
        self.assertEqual(sent, [2])
        self.assertFalse(registration(self.store, "alex", None)["devices"])

    def test_live_grants_and_quiet(self):
        self.enable()
        self.store.settings(
            "alex", {"quiet": {"zone": "UTC", "start": "18:00", "end": "20:00"}}
        )
        self.submit()
        seen = []
        flush(self.store, lambda *args: seen.append(True))
        self.assertFalse(seen)
        self.now += 3700
        self.config["push"]["audiences"] = {}
        flush(self.store, lambda *args: seen.append(True))
        self.assertFalse(seen)
        self.assertEqual(
            self.store.db.execute("SELECT count(*) FROM push_queue").fetchone()[0], 0
        )

    def test_read_reminder_and_revision(self):
        self.enable()
        id = self.submit()
        self.store.act("alex", id, 1, "read")
        self.assertFalse(self.store.inbox("alex")[0]["acknowledged"])
        self.store.act("alex", id, 1, "unread")
        self.store.act("alex", id, 1, "snooze", 15)
        self.assertFalse(self.store.inbox("alex"))
        self.assertTrue(self.store.inbox("sam"))
        self.now += 901
        self.assertFalse(self.store.inbox("alex")[0]["read"])
        self.submit(revision=2)
        with self.assertRaises(Conflict):
            self.store.act("alex", id, 1, "dismissed")
        self.store.act("alex", id, 2, "dismissed")
        self.assertTrue(self.store.inbox("alex", True)[0]["dismissed"])

    def test_project_and_channel_filters(self):
        self.enable()
        self.store.settings(
            "alex", {"muted": ["other"], "events": {"ticket.delivery": ["inbox"]}}
        )
        self.submit(project="other")
        self.submit(
            key="b", project="example", ticket="t", type="ticket.delivery", result=True
        )
        self.assertEqual([x["ticket"] for x in self.store.inbox("alex")], ["t"])
        seen = []
        flush(self.store, lambda *a: seen.append(True))
        self.assertFalse(seen)

    def test_device_sync_and_project_revocation(self):
        from messenger.gateway import Gateway

        gateway = self.store.gateway = Gateway(self.config["users"])
        id = self.submit()
        before = gateway.wait("alex", "")
        other = gateway.wait("sam", "")
        self.store.act("alex", id, 1, "read")
        self.assertNotEqual(before, gateway.wait("alex", ""))
        self.assertEqual(other, gateway.wait("sam", ""))
        self.config["users"]["alex"] = []
        self.assertEqual(self.store.inbox("alex", True), [])
        with self.assertRaises(Forbidden):
            self.store.act("alex", id, 1, "unread")
