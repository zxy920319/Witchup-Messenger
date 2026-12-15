"""One-time provisioning on RP4. Run inside a fresh restricted deployment folder."""

import json
import os
import secrets
import subprocess
from pathlib import Path

os.umask(0o077)


def run(*args):
    subprocess.run(args, check=True)


root = Path.cwd()
image = "eclipse-mosquitto@sha256:75d6662dee52c947dc9dd9c29f1d8d7ffef78ddaf38001caa09755681e8bbc98"
private = root / "private"
private.mkdir()
broker = private / "broker"
service = private / "messenger"
for path in (broker, service, private / "hub", private / "home"):
    path.mkdir()
(root / ".env").write_text(f"PRIVATE_DIR={private}\n")
run(
    "openssl",
    "req",
    "-newkey",
    "ec",
    "-pkeyopt",
    "ec_paramgen_curve:prime256v1",
    "-nodes",
    "-x509",
    "-days",
    "365",
    "-subj",
    "/CN=mosquitto",
    "-addext",
    "subjectAltName=DNS:mosquitto,DNS:broker,IP:127.0.0.1",
    "-keyout",
    broker / "key.pem",
    "-out",
    broker / "cert.pem",
)
(service / "ca.pem").write_bytes((broker / "cert.pem").read_bytes())


def token():
    return secrets.token_urlsafe(36)


pw = token()
(broker / "passwords").write_text("messenger:" + pw + "\n")
(broker / "acl").write_text("""user messenger
topic write witchup/v1/services/messenger/status
topic write witchup/v1/users/owner/notices
""")
home = token()
owner = token()
(private / "home" / "producer").write_text(home)
(private / "hub" / "owner").write_text(owner)
waste = "waste-watch.collection.reminder"
walk = "dog-walk.plan"
config = {
    "paused": True,
    "interactive": False,
    "users": {"owner": ["household"]},
    "credentials": {
        home: {"role": "producer", "id": "witchup-home", "audiences": ["household"]},
        owner: {"role": "user", "id": "owner"},
        token(): {"role": "operator", "id": "ops"},
    },
    "mqtt": {
        "host": "mosquitto",
        "port": 8883,
        "user": "messenger",
        "password": pw,
        "ca": "/run/private/ca.pem",
    },
    "routes": {
        ch: {
            "channel": ch,
            "user": "owner",
            "audiences": ["household"],
            "sources": ["witchup-home"],
            "types": types,
            "socket": "/run/bridge/home.sock",
            "idempotent": ch in ("ha", "mirror"),
            "retract": ch != "phone",
        }
        for ch, types in {
            "ha": [waste],
            "phone": [walk],
            "wake": [waste, walk],
            "mirror": [waste, walk],
        }.items()
    },
}
(service / "service.json").write_text(json.dumps(config))
run(
    "docker",
    "run",
    "--rm",
    "--network",
    "none",
    "-v",
    str(private) + ":/p",
    "--entrypoint",
    "sh",
    image,
    "-ec",
    "mosquitto_passwd -U /p/broker/passwords; chown -R 1883:1883 /p/broker; chown -R 10001:10001 /p/messenger; chown -R 65534:65534 /p/hub; chown -R 0:0 /p/home",
)
