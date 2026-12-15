"""Offline reconciliation. No provider calls. Both senders must be paused."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Attempt:
    occurrence: str
    destination: str
    status: str


def reconcile(eligible, attempts):
    """Classify per destination so a successful screen never repeats on phone failure."""
    remaining = set(eligible)
    uncertain = set()
    accepted = set()
    for attempt in attempts:
        key = attempt.occurrence, attempt.destination
        if key not in remaining:
            continue
        if attempt.status == "accepted":
            accepted.add(key)
        elif attempt.status not in ("failed", "skipped", "stopped", "not-sent"):
            uncertain.add(key)
    return {
        "resume": remaining - accepted - uncertain,
        "hold": uncertain - accepted,
        "sent": accepted,
    }


class Simulation:
    """Single-source rehearsal with explicit pause and per-destination evidence."""

    def __init__(self):
        self.active = "legacy"
        self.attempts = []

    def pause(self):
        self.active = None

    def resume(self, sender):
        if self.active or sender not in ("legacy", "messenger"):
            raise ValueError("pause both senders before switching")
        self.active = sender

    def dispatch(self, sender, eligible, simulate):
        if self.active != sender:
            raise RuntimeError("sender disabled")
        for occurrence, destination in sorted(
            reconcile(eligible, self.attempts)["resume"]
        ):
            try:
                result = simulate(occurrence, destination)
            except TimeoutError:
                result = "uncertain"
            self.attempts.append(Attempt(occurrence, destination, result))
        return reconcile(eligible, self.attempts)
