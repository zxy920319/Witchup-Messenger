"""Run a disposable broker and real MQTT 5 clients with Docker Compose."""

import json
import subprocess
import tempfile
import uuid
from temporary import rehearsal
from datetime import UTC, datetime
from pathlib import Path

compose = [
    "docker",
    "compose",
    "-p",
    "witchup-test-" + uuid.uuid4().hex,
    "-f",
    str(Path(__file__).with_name("compose.yaml")),
]


def run(*args, check=True):
    result = subprocess.run(
        [*compose, *args], capture_output=True, text=True, timeout=60, check=False
    )
    if check and result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result


def client(tool, user, *args, **kwargs):
    auth = ["-u", user, "-P", "fixture-" + user] if user else []
    return run(
        "exec",
        "-T",
        "broker",
        "mosquitto_" + tool,
        "-h",
        "127.0.0.1",
        "-V",
        "5",
        "-q",
        "1",
        *auth,
        *args,
        **kwargs,
    )


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def publish(user, topic, body, *flags, denied=False):
    result = client("pub", user, "-t", topic, "-m", body, "-d", *flags, check=False)
    log = result.stdout + result.stderr
    require(
        ("RC:135" in log or "Not authorized" in log)
        if denied
        else (result.returncode == 0 and ("RC:0)" in log or "RC:16)" in log)),
        log,
    )


def snapshot(user, topic, expected):
    result = client(
        "sub", user, "-t", topic, "-C", "1", "-W", "2", "-F", "%r %p", check=False
    )
    if expected is None:
        require(result.returncode == 27 and not result.stdout, result)
    else:
        require(
            result.returncode == 0 and result.stdout.strip() == "1 " + expected, result
        )


def test():
    run("up", "--wait", "--wait-timeout", "20")
    board = "witchup/v1/projects/alpha/board/"
    status = "witchup/v1/services/demo/status"
    body = json.dumps(
        {
            "version": 1,
            "display_name": "Demo",
            "state": "up",
            "observed_at": datetime.now(UTC).isoformat(),
            "ttl_seconds": 60,
        }
    )
    publish(None, status, "bad", denied=True)
    publish(
        "monitor", status, body, "-r", "-D", "publish", "message-expiry-interval", "60"
    )
    snapshot("observer", status, body)
    activity = json.dumps({**json.loads(body), "state": "idle", "ttl_seconds": 2})
    publish(
        "monitor",
        "witchup/v1/agents/demo/status",
        activity,
        "-r",
        "-D",
        "publish",
        "message-expiry-interval",
        "2",
    )
    snapshot("observer", "witchup/v1/agents/demo/status", activity)
    publish("observer", status, "bad", denied=True)
    publish("alpha", board + "revision", "bad", denied=True)
    # A retained probe makes the forbidden message available before subscribing.
    # This deliberately breaks the publisher contract in this disposable lab.
    publish("hub", board + "revision", "probe", "-r")
    snapshot("alpha", board + "revision", "probe")
    snapshot("beta", board + "revision", None)
    snapshot("beta", "witchup/v1/#", None)
    own = board.replace("/alpha/", "/beta/") + "revision"
    publish("hub", own, "control", "-r")
    snapshot("beta", own, "control")
    publish("hub", own, "", "-r")
    publish("hub", board + "revision", "", "-r")
    publish(
        "hub",
        board + "revision",
        json.dumps(
            {
                "version": 1,
                "event_id": "move-42",
                "project": "alpha",
                "source": "witchup-hub",
                "committed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "card": "demo",
                "column": "done",
                "position": 0,
                "revision": 42,
            }
        ),
    )
    publish("hub", board + "preview", '{"card":"demo"}')
    snapshot("alpha", board + "#", None)
    print("PASS authentication, ACLs and transient board events")
    run("up", "--wait", "--wait-timeout", "20", "--force-recreate")
    snapshot("observer", status, body)
    snapshot("observer", "witchup/v1/agents/demo/status", None)
    print("PASS expiry")
    print("PASS retained status after container replacement")
    # Restore a clean-stop snapshot into an independent Docker volume.
    with tempfile.TemporaryDirectory() as folder:
        archive = str(Path(folder) / "mosquitto.db")
        run("stop", "broker")
        run("cp", "broker:/mosquitto/data/mosquitto.db", archive)
        original = compose[3]
        compose[3] = original + "-restore"
        try:
            run("create", "broker")
            run("cp", archive, "broker:/mosquitto/data/mosquitto.db")
            run("up", "--wait", "--wait-timeout", "20")
            snapshot("observer", status, body)
        finally:
            try:
                run("down", "-v")
            finally:
                compose[3] = original
        run("up", "--wait", "--wait-timeout", "20")
        snapshot("observer", status, body)
        print("PASS independent broker restore and rollback")


if __name__ == "__main__":
    with rehearsal(broker_only=True) as (project, overlay):
        compose[3] = project
        compose.extend(["-f", overlay])
        try:
            test()
        except Exception:
            print(run("logs", check=False).stdout)
            raise
        finally:
            run("down", "-v")
