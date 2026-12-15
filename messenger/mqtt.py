"""MQTT 5 snapshots and durable invalidations. No notification text on MQTT."""

import json
import threading
import time
from datetime import UTC, datetime

from paho.mqtt import client as mqtt

from .gateway import flush_board
from .policy import check, identifier


class Publisher:
    """Serialize QoS 1 writes and check the actual MQTT 5 PUBACK reason."""

    def __init__(self, client):
        self.client = client
        self.condition = threading.Condition()
        self.mid = None
        self.result = None
        client.on_publish = self.ack

    def ack(self, client, userdata, mid, reason, properties):
        with self.condition:
            if self.mid == mid:
                self.result = not reason.is_failure
                self.condition.notify()

    def send(self, topic, payload, **options):
        with self.condition:
            receipt = self.client.publish(topic, payload, qos=1, **options)
            if receipt.rc != mqtt.MQTT_ERR_SUCCESS:
                return False
            self.mid = receipt.mid
            self.result = None
            self.condition.wait_for(lambda: self.result is not None, 5)
            return self.result is True


def snapshot(client, kind, name, state, ttl=60, *, display_name=None):
    identifier(name)
    display_name = name if display_name is None else display_name
    check(
        isinstance(display_name, str)
        and 0 < len(display_name) <= 64
        and display_name.isprintable()
    )
    allowed = {
        "agents": {"idle", "busy", "running", "failed", "recovered"},
        "services": {"up", "down", "degraded", "failed", "recovered"},
    }
    check(kind in allowed and state in allowed[kind])
    check(type(ttl) is int and 0 < ttl <= 3600)
    props = mqtt.Properties(mqtt.PacketTypes.PUBLISH)
    props.MessageExpiryInterval = ttl
    payload = json.dumps(
        {
            "version": 1,
            "display_name": display_name,
            "state": state,
            "observed_at": datetime.now(UTC).isoformat(),
            "ttl_seconds": ttl,
        }
    )
    return client.send(
        f"witchup/v1/{kind}/{name}/status",
        payload,
        retain=True,
        properties=props,
    )


def flush(store, client):
    with store.transaction() as db:
        row = db.execute("SELECT * FROM changes ORDER BY seq LIMIT 1").fetchone()
    if not row:
        return False
    payload = json.dumps({k: row[k] for k in ("seq", "id", "revision")})
    accepted = client.send(
        f"witchup/v1/users/{row['user']}/notices", payload, retain=False
    )
    if not accepted:
        return False
    with store.transaction() as db:
        db.execute("DELETE FROM changes WHERE seq=?", (row["seq"],))
    return True


def publish_loop(store, stop):
    config = store.config["mqtt"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    client.username_pw_set(config["user"], config["password"])
    client.tls_set(ca_certs=config.get("ca"))
    client.connect_async(config["host"], config.get("port", 8883))
    publisher = Publisher(client)
    if store.gateway:
        store.gateway.connect(client)
    client.loop_start()
    next_status = 0
    try:
        while not stop.wait(0.1):
            if not client.is_connected():
                continue
            try:
                if time.monotonic() >= next_status and snapshot(
                    publisher, "services", "messenger", "up"
                ):
                    next_status = time.monotonic() + 25
                board = store.gateway and flush_board(store, publisher)
                if not flush(store, publisher) and not board:
                    stop.wait(0.5)
            except (RuntimeError, ValueError, OSError):
                stop.wait(2)
    finally:
        client.disconnect()
        client.loop_stop()
