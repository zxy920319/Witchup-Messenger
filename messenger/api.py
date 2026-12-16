"""Private JSON API. Bind behind a TLS reverse proxy, never directly to the Internet."""

import hmac
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .policy import Conflict, Forbidden, check
from .store import encode


class Paused(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def dispatch(self):
        store = self.server.store
        auth = self.headers.get("Authorization", "").encode()
        identity = next(
            (
                v
                for k, v in store.config["credentials"].items()
                if k and hmac.compare_digest(auth, ("Bearer " + k).encode())
            ),
            None,
        )
        if not identity:
            raise Forbidden
        data = {}
        if self.command == "POST":
            check(self.headers.get_content_type() == "application/json")
            size = int(self.headers.get("Content-Length", "0"))
            check(0 < size <= 32768)
            data = json.loads(self.rfile.read(size))
            check(isinstance(data, dict))
        path = self.command + " " + self.path
        role = identity["role"]
        user = identity["id"]
        if store.config.get("paused") and role != "operator":
            raise Paused
        if role == "producer":
            if (
                path == "POST /v1/board"
                and store.gateway
                and identity.get("board_user") in store.config["users"]
            ):
                check(not data)
                with store.transaction() as db:
                    db.execute(
                        "INSERT INTO board_changes VALUES (?,1,1) ON CONFLICT(user) DO UPDATE SET revision=revision+1,pending=1",
                        (identity["board_user"],),
                    )
                return {"ok": True}
            if path == "POST /v1/notices":
                return store.submit(identity, data)
            if path == "GET /v1/decisions":
                return store.decisions(identity)
            if path == "POST /v1/outcome":
                check(isinstance(data["id"], str))
                store.outcome(identity, data["id"], data["result"])
                return {"ok": True}
        if role == "operator" and path == "GET /v1/metrics":
            return store.metrics()
        if role == "operator" and path == "GET /v1/exceptions":
            return store.exceptions()
        if role == "operator" and path == "POST /v1/reconcile":
            store.reconcile(data["seq"], data["id"], data["revision"], data["observed"])
            return {"ok": True}
        if role == "device" and path == "GET /v1/active":
            device = store.config["routes"][user]
            return store.inbox(device["user"], device=device)
        if role == "user" and user in store.config["users"]:
            if path == "GET /v1/changes" and store.gateway:
                return store.gateway.wait(
                    user, self.headers.get("X-Messenger-Cursor", "")
                )
            if self.path == "/v1/push":
                from .push import registration

                return registration(
                    store, user, data if self.command == "POST" else None
                )
            if path == "GET /v1/desktop":
                if "desktop" not in store.settings(user).get("channels", []):
                    return []
                audiences = store.config.get("desktop_audiences", {}).get(user, [])
                return store.inbox(
                    user,
                    device={"user": user, "channel": "desktop", "audiences": audiences},
                )
            if path == "GET /v1/active":
                return store.inbox(user)
            if path == "GET /v1/history":
                return store.inbox(user, history=True)
            if self.path == "/v1/preferences":
                return store.settings(user, data if self.command == "POST" else None)
            if path == "POST /v1/state":
                check(isinstance(data["id"], str))
                store.act(
                    user,
                    data["id"],
                    data["revision"],
                    data["action"],
                    data.get("choice"),
                )
                return {"ok": True}
        raise Forbidden

    def handle_api(self):
        try:
            result = self.dispatch()
            code = 200
        except Forbidden:
            code, result = 403, {"error": "forbidden"}
        except Paused:
            code, result = 503, {"error": "maintenance"}
        except Conflict:
            code, result = 409, {"error": "revision or state conflict"}
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            code, result = 400, {"error": "invalid request"}
        except Exception:  # noqa: BLE001 - keep request and provider details private
            logging.getLogger(__name__).error("API request failed")
            code, result = 500, {"error": "internal error"}
        raw = encode(result).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = handle_api


def server(store, address=("127.0.0.1", 8787)):
    http = ThreadingHTTPServer(address, Handler)
    http.store = store
    return http
