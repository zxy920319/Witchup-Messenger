"""Run from the root with python -m deploy.rehearse. Only disposable credentials."""

import json
from broker.temporary import labels, rehearsal
import os
import queue
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

from paho.mqtt import client as mqtt

from examples.calendar_bridge import http_sender, utc
from messenger.mqtt import Publisher, snapshot


def setup(root, project):
    broker = root / "broker"
    service = root / "messenger"
    broker.mkdir()
    service.mkdir()
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    subprocess.run(
        [
            openssl,
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-x509",
            "-days",
            "1",
            "-subj",
            "/CN=broker",
            "-addext",
            "subjectAltName=DNS:broker,DNS:mosquitto,IP:127.0.0.1",
            "-keyout",
            "key.pem",
            "-out",
            "cert.pem",
        ],
        cwd=broker,
        check=True,
        stderr=subprocess.DEVNULL,
    )
    shutil.copy(broker / "cert.pem", service / "ca.pem")
    (broker / "acl").write_text("""user messenger
topic write witchup/v1/services/messenger/status
topic write witchup/v1/users/+/notices
user rp5
topic read witchup/v1/services/messenger/status
user alex
topic read witchup/v1/users/alex/notices
topic read witchup/v1/services/messenger/status
topic read witchup/v1/agents/demo/status
user agent
topic write witchup/v1/agents/demo/status
user legacy
topic readwrite switchbot/test/status
""")
    (broker / "passwords").write_text(
        "".join(
            f"{u}:fixture-{u}\n"
            for u in ("messenger", "alex", "rp5", "agent", "legacy")
        )
    )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            *(arg for k,v in labels(project).items() for arg in ("--label", f"{k}={v}")),
            "-v",
            str(broker) + ":/lab",
            "--entrypoint",
            "sh",
            "eclipse-mosquitto@sha256:75d6662dee52c947dc9dd9c29f1d8d7ffef78ddaf38001caa09755681e8bbc98",
            "-ec",
            "chmod 600 /lab/passwords; mosquitto_passwd -U /lab/passwords; chmod 644 /lab/key.pem /lab/passwords",
        ],
        check=True,
    )
    config = json.loads(Path("examples/lab.json").read_text())
    config["mqtt"] = {
        "host": "mosquitto",
        "user": "messenger",
        "password": "fixture-messenger",
        "ca": "/run/private/ca.pem",
    }
    (service / "service.json").write_text(json.dumps(config))


def retry(fn):
    for _ in range(12):
        try:
            return fn()
        except OSError:
            time.sleep(0.25)
    raise TimeoutError("service unavailable")


def run(root):
    with rehearsal() as (project, overlay):
        check(root, project, overlay)


def check(root, project, overlay):
    setup(root, project)
    env = {
        **os.environ,
        "PRIVATE_DIR": str(root),
        "PRIVATE_IP": "127.0.0.1",
        "BROKER_ALIAS": "mosquitto",
        "MQTT_PORT": "0",
        "HTTP_PORT": "0",
        "WSS_PORT": "0",
    }


    def compose(*args):
        return subprocess.check_output(
            ["docker", "compose", "-p", project, "-f", "deploy/compose.yaml", "-f", overlay, *args],
            env=env,
            text=True,
            timeout=100,
        ).strip()

    clients = []
    try:
        compose("up", "-d", "--build")
        port = int(compose("port", "broker", "8883").split(":")[-1])
        url = "http://" + compose("port", "messenger", "8787")

        def get(path, key="alex"):
            with urlopen(
                Request(
                    url + "/v1/" + path, headers={"Authorization": "Bearer demo-" + key}
                ),
                timeout=2,
            ) as res:
                return json.load(res)

        retry(lambda: get("active"))
        messages = queue.Queue()

        def connect(user, *, wss=False):
            c = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                protocol=mqtt.MQTTv5,
                transport="websockets" if wss else "tcp",
            )
            c.username_pw_set(user, "fixture-" + user)
            c.tls_set(ca_certs=str(root / "broker/cert.pem"))
            c.on_message = lambda client, data, msg: messages.put(
                (user, msg.topic, json.loads(msg.payload))
            )
            c.on_connect = lambda client, *_: client.subscribe("witchup/v1/#", qos=1)
            target = (
                int(compose("port", "broker", "9001").split(":")[-1]) if wss else port
            )
            retry(lambda: c.connect("127.0.0.1", target))
            c.loop_start()
            clients.append(c)
            return c

        def receive(user, end):
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                who, topic, payload = messages.get(
                    timeout=max(0.1, deadline - time.monotonic())
                )
                if who == user and topic.endswith(end):
                    return payload
            raise TimeoutError(end)

        alex = connect("alex", wss=True)
        receive("alex", "messenger/status")
        remote = connect("rp5")
        receive("rp5", "messenger/status")
        remote.disconnect()
        legacy = connect("legacy")
        # A separate legacy-style client continues to exchange messages during the outage.
        for _ in range(50):
            if legacy.is_connected():
                break
            time.sleep(0.1)
        legacy.subscribe("switchbot/test/status", qos=1)
        legacy.publish("switchbot/test/status", '{"online":true}', qos=1)
        assert receive("legacy", "test/status") == {"online": True}
        legacy.disconnect()
        legacy.loop_stop()
        legacy = connect("legacy")
        for _ in range(50):
            if legacy.is_connected():
                break
            time.sleep(0.1)
        legacy.subscribe("switchbot/test/status", qos=1)
        legacy.publish("switchbot/test/status", '{"restart":true}', qos=1)
        assert receive("legacy", "test/status") == {"restart": True}
        assert alex.is_connected()
        agent = connect("agent")
        publisher = Publisher(agent)
        for _ in range(50):
            if agent.is_connected():
                break
            time.sleep(0.1)
        assert not snapshot(publisher, "agents", "forbidden", "busy")
        for state in ("running", "idle", "failed", "recovered"):
            assert snapshot(
                publisher, "agents", "demo", state, display_name="Test agent"
            )
            observed = receive("alex", "demo/status")
            assert set(observed) == {
                "version",
                "display_name",
                "observed_at",
                "ttl_seconds",
                "state",
            }
            assert observed["state"] == state and observed["version"] == 1
        assert not get("active")
        send = http_sender(url, "demo-hub")
        body = {
            "source": "witchup-hub",
            "type": "agent.completed",
            "version": 1,
            "key": "job/1",
            "revision": 1,
            "title": "Done",
            "message": "Synthetic completion",
            "audience": "household",
            "priority": "normal",
            "actions": [],
            "expires_at": utc(datetime.now(UTC) + timedelta(minutes=5)),
        }
        receipt = send(body)
        event = receive("alex", "alex/notices")
        assert set(event) == {"id", "revision", "seq"} and event["id"] == receipt["id"]
        assert alex.is_connected() and len(get("active")) == 1
        for _ in range(30):
            if get("metrics", "ops").get("accepted") == 4:
                break
            time.sleep(0.2)
        assert get("metrics", "ops").get("accepted") == 4
        compose("restart", "messenger")
        url = "http://" + compose("port", "messenger", "8787")
        send = http_sender(url, "demo-hub")
        retry(lambda: get("active"))
        assert send(body) == receipt
        assert get("metrics", "ops")["accepted"] == 4
        connect("rp5")
        receive("rp5", "messenger/status")
        print(
            "PASS TLS ACLs, agent activity, RP5 disconnect/reconnect, scoped change, service restart and deduplication"
        )
    except Exception:
        print(compose("logs", "--tail", "10"))
        raise
    finally:
        for c in clients:
            c.disconnect()
            c.loop_stop()
        compose("down", "-v", "--rmi", "local")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
