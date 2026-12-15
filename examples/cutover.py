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
