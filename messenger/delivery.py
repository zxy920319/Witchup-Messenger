"""One serial worker per destination. No cross-destination head-of-line blocking."""

import json
import logging
import math
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request_for(route, job, now):
    channel = route["channel"]
    tag = "witchup_" + job["id"]
    clear = job["op"] == "clear"
    path = ""
    payload = {"id": tag, "operation": job["op"], "revision": job["revision"]}
    if not clear:
        body = json.loads(job["body"])
        payload.update(
            title=body["title"], message=body["message"], expires_at=body["expires_at"]
        )
        ttl = max(0, math.ceil(job["expires"] - now))
    if channel == "ha":
        path = "/api/services/persistent_notification/" + (
            "dismiss" if clear else "create"
        )
        payload = {"notification_id": tag}
        if not clear:
            payload.update(title=body["title"], message=body["message"])
    elif channel == "phone":
        path = "/api/services/notify/" + route["service"]
        payload = {
            "message": "clear_notification" if clear else body["message"],
            "data": {"tag": tag},
        }
        if not clear:
            payload["title"] = body["title"]
            payload["data"]["ttl"] = ttl
    elif channel == "wake":
        payload = {"id": tag, "operation": "wake"}
    url = route["url"].rstrip("/") + path
    if urlsplit(url).scheme != "https":
        raise ValueError("HTTPS required")
    return Request(
        url,
        json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + route["token"],
            "Idempotency-Key": f"{tag}-{job['revision']}-{job['op']}",
        },
    )


def local_send(route, job):
    data = {
        "channel": route["channel"],
        "id": job["id"],
        "op": job["op"],
        "revision": job["revision"],
    }
    if job["op"] == "send":
        body = json.loads(job["body"])
        data.update({k: body[k] for k in ("type", "title", "message", "expires_at")})
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(8)
        try:
            sock.connect(route["socket"])
        except OSError:
            return "retry"
        try:
            sock.sendall(json.dumps(data, ensure_ascii=False).encode() + b"\n")
            with sock.makefile("rb") as reply:
                status = reply.readline(32)
            if status == b"ok\n":
                return "accepted"
            if status == b"denied\n":
                return "failed"
        except OSError:
            pass
        return "retry" if route.get("idempotent") else "uncertain"


def send(route, job, now):
    if route.get("simulate"):
        return "accepted"
    if job["op"] == "send" and job["expires"] <= now:
        return "failed"
    if "socket" in route:
        return local_send(route, job)
    request = request_for(route, job, now)
    try:
        with build_opener(NoRedirect).open(request, timeout=5) as response:
            return "accepted" if 200 <= response.status < 300 else "failed"
    except HTTPError as exc:
        exc.close()
        if exc.code == 429:
            return "retry"
        if exc.code >= 500 or exc.code == 408:
            return "retry" if route.get("idempotent") else "uncertain"
        return "failed"
    except URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            return "retry"
        return "retry" if route.get("idempotent") else "uncertain"
    except TimeoutError:
        return "retry" if route.get("idempotent") else "uncertain"


def worker(store, dest, stop):
    while not stop.is_set():
        try:
            if store.deliver(dest, send):
                continue
        except Exception:  # noqa: BLE001 - keep other attempts running
            logging.getLogger(__name__).error("worker failed for destination %s", dest)
        stop.wait(1)
