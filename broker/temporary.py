"""Lifetime of a disposable Compose rehearsal. Never used by production."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import uuid


def lock(file):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def cleanup(project):
    # A separate machine may share this daemon. Require our local lease AND labels.
    for kind in ("container", "network", "volume", "image"):
        args = ["docker", kind, "ls", "-q"]
        if kind == "container":
            args.append("-a")
        for key, value in labels(project).items():
            args.extend(["--filter", f"label={key}={value}"])
        ids = subprocess.check_output(args, text=True, timeout=30).split()
        for resource in set(ids):
            # Leave referenced volumes, networks and images alone.
            cmd = ["docker", kind, "rm"]
            if kind == "container":
                cmd.extend(["-f", "-v"])
            subprocess.run([*cmd, resource], check=True, timeout=45)


def labels(project):
    return {"witchup.product": "messenger", "witchup.temporary": "true",
            "witchup.purpose": "rehearsal", "witchup.run": project}


@contextmanager
def rehearsal(broker_only=False):
    directory = Path.home() / ".witchup" / "rehearsals"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for old in directory.glob("rehearse-*.lock"):
        if not re.fullmatch(r"rehearse-[a-f0-9]{32}", old.stem) or old.is_symlink():
            continue
        try:
            with old.open("r+b") as f:
                lock(f)
                cleanup(old.stem)
            old.unlink(missing_ok=True)
        except OSError:
            continue  # Concurrent rehearsal or another cleanup won the lease.
    project = "rehearse-" + uuid.uuid4().hex
    marker = directory / (project + ".lock")
    tag = labels(project)
    overlay = {
        "services": {"broker": {"labels": tag, "restart": "no"}},
        "volumes": {v: {"labels": tag} for v in
                    (["data"] if broker_only else ["messenger-data", "broker-data"])},
    }
    if not broker_only:
        overlay["networks"] = {"default": {"labels": tag}}
        overlay["services"]["messenger"] = {
            "build": {"labels": tag}, "labels": tag, "restart": "no",
        }

    def stop(*_):
        raise SystemExit(143)

    with marker.open("x+b") as f, tempfile.TemporaryDirectory() as tmp:
        lock(f)
        config = Path(tmp) / "temporary.json"
        config.write_text(json.dumps(overlay))
        previous = signal.signal(signal.SIGTERM, stop)
        try:
            yield project, str(config)
        finally:
            signal.signal(signal.SIGTERM, previous)
            cleanup(project)
            f.close()
            marker.unlink(missing_ok=True)
