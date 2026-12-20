"""Run explicitly with python -m test.docker_cleanup on a local Docker host."""
import os
import subprocess
import sys
from broker.temporary import labels, rehearsal


def make(project):
    args = [a for k, v in labels(project).items() for a in ("--label", f"{k}={v}")]
    subprocess.run(["docker", "volume", "create", *args, project], check=True,
                   stdout=subprocess.DEVNULL)
    return project


def exists(name):
    return subprocess.run(["docker", "volume", "inspect", name],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


if __name__ == "__main__":
    if "--interrupt" in sys.argv:
        with rehearsal() as (run, _):
            print(make(run), flush=True)
            os._exit(17)
    with rehearsal() as (parent, _):
        make(parent)
        try:
            with rehearsal() as (child, _):
                make(child)
                raise ValueError("fixture")
        except ValueError:
            pass
        assert exists(parent) and not exists(child)
        stopped = subprocess.run([sys.executable, "-m", "test.docker_cleanup", "--interrupt"],
                                 capture_output=True, text=True)
        name = stopped.stdout.strip()
        assert stopped.returncode == 17 and exists(name)
        with rehearsal():
            assert not exists(name) and exists(parent)
    assert not exists(parent)
    print("PASS normal, failure, interrupted run recovery and parallel isolation")
