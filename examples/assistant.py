"""No actuator. The origin polls pending choices, then rechecks Home facts."""

from datetime import datetime


def recommendation(expires):
    return {
        "version": 1,
        "source": "assistant",
        "type": "heating.open-window",
        "audience": "household",
        "key": "recommendation/window/1",
        "revision": 1,
        "priority": "normal",
        "expires_at": expires,
        "title": "Window open",
        "message": "Pause heating while the window is open?",
        "actions": [
            {"id": "pause", "label": "Pause heating"},
            {"id": "later", "label": "Remind later"},
            {"id": "ignore", "label": "Ignore"},
        ],
    }


def simulate_home(
    request, decision, now, *, window_open, authorized, fake_result="timeout"
):
    if (
        decision["key"] != request["key"]
        or decision["revision"] != request["revision"]
        or now >= datetime.fromisoformat(request["expires_at"])
    ):
        return "rejected"
    if not authorized or not window_open:
        return "rejected"
    if decision["choice"] == "ignore":
        return "ignored"
    if decision["choice"] == "later":
        return "snoozed"
    if decision["choice"] != "pause":
        return "rejected"
    return {"timeout": "unknown", "success": "executed", "failure": "failed"}[
        fake_result
    ]
