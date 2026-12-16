"""Validation shared by HTTP ingestion and the delivery worker."""

import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CHANNELS = {"mirror", "phone", "ha", "desktop", "wake"}
PRIORITIES = {"low", "normal", "high"}
BASE = {"version", "source", "audience", "key", "revision", "operation"}
CONTENT = {"title", "message", "priority", "type", "expires_at", "actions"}


class Forbidden(Exception):
    pass


class Conflict(Exception):
    pass


def check(condition):
    if not condition:
        raise ValueError("invalid input")


def string(value, limit=128):
    check(isinstance(value, str) and 0 < len(value) <= limit and value.strip())


def identifier(value):
    string(value)
    check(re.fullmatch(r"[a-zA-Z0-9._-]+", value))


def validate(body, principal):
    check(isinstance(body, dict) and set(body) >= BASE - {"operation"})
    check(type(body["version"]) is int and body["version"] == 1)
    check(type(body["revision"]) is int and 0 < body["revision"] < 2**53)
    identifier(body["source"])
    identifier(body["audience"])
    if (
        body["source"] != principal["id"]
        or body["audience"] not in principal["audiences"]
    ):
        raise Forbidden
    string(body["key"], 512)
    op = body.get("operation", "upsert")
    check(op in ("upsert", "cancel", "resolve"))
    if op != "upsert":
        check(set(body) == BASE)
        return None
    check(
        BASE - {"operation"} | CONTENT
        <= set(body)
        <= BASE | CONTENT | {"project", "ticket", "result"}
    )
    for field in ("project", "ticket"):
        if field in body:
            identifier(body[field])
    if "result" in body:
        check(type(body["result"]) is bool and "ticket" in body)
    check("ticket" not in body or "project" in body)
    identifier(body["type"])
    check(body["priority"] in tuple(PRIORITIES))
    string(body["title"], 200)
    string(body["message"], 4096)
    actions = body["actions"]
    check(isinstance(actions, list) and len(actions) <= 8)
    seen = set()
    for action in actions:
        check(isinstance(action, dict) and set(action) == {"id", "label"})
        identifier(action["id"])
        string(action["label"], 80)
        check(action["id"] not in seen)
        seen.add(action["id"])
    stamp = body["expires_at"]
    string(stamp)
    check(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", stamp))
    return datetime.fromisoformat(stamp).timestamp()


def preferences(p):
    check(
        isinstance(p, dict)
        and set(p)
        <= {
            "channels",
            "sources",
            "types",
            "priorities",
            "quiet",
            "muted",
            "projects",
            "events",
            "digest",
            "inbox",
        }
    )
    for k, options in (
        ("channels", CHANNELS),
        ("sources", None),
        ("types", None),
        ("priorities", PRIORITIES),
    ):
        if k not in p:
            continue
        check(isinstance(p[k], list))
        for value in p[k]:
            identifier(value)
            check(options is None or value in options)
    if "inbox" in p:
        check(type(p["inbox"]) is bool)
    for k in ("muted", "projects"):
        check(isinstance(p.get(k, []), list))
        for value in p.get(k, []):
            identifier(value)
    rules = p.get("events", {})
    check(isinstance(rules, dict))
    for event, channels in rules.items():
        identifier(event)
        check(
            isinstance(channels, list)
            and all(c in CHANNELS | {"push", "inbox"} for c in channels)
        )
    if "digest" in p:
        check(type(p["digest"]) is int and 0 <= p["digest"] < 1440)
    if "quiet" in p:
        q = p["quiet"]
        check(
            isinstance(q, dict)
            and {"zone", "start", "end"}
            <= set(q)
            <= {"zone", "start", "end", "except_priorities"}
        )
        exceptions = q.get("except_priorities", [])
        check(
            isinstance(exceptions, list)
            and all(v in tuple(PRIORITIES) for v in exceptions)
        )
        string(q["zone"])
        try:
            ZoneInfo(q["zone"])
        except ZoneInfoNotFoundError:
            raise ValueError("unknown zone") from None
        for key in ("start", "end"):
            string(q[key])
            check(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", q[key]))
        check(q["start"] != q["end"])


def selected(body, channel, p):
    project = body.get("project")
    if project and (
        project in p.get("muted", [])
        or ("projects" in p and project not in p["projects"])
    ):
        return False
    rules = p.get("events", {})
    if body["type"] in rules:
        return channel in rules[body["type"]]
    return channel == "inbox" or not body["type"].endswith(".progress")


def eligibility(body, route, p, now):
    if not selected(body, route["channel"], p):
        return "skip"
    if any(
        field in route and body[key] not in route[field]
        for field, key in (("sources", "source"), ("types", "type"))
    ):
        return "skip"
    if body["audience"] not in route["audiences"]:
        return "skip"
    if route["channel"] in ("mirror", "wake") and body["audience"] != "household":
        return "skip"
    for key, value in (
        ("channels", route["channel"]),
        ("types", body["type"]),
        ("sources", body["source"]),
        ("priorities", body["priority"]),
    ):
        if key == "channels" and route["channel"] == "push":
            continue
        if key in p and value not in p[key]:
            return "skip"
    if "quiet" in p:
        q = p["quiet"]
        if body["priority"] in q.get("except_priorities", []):
            return "send"
        t = datetime.fromtimestamp(now, ZoneInfo(q["zone"])).strftime("%H:%M")
        start, end = q["start"], q["end"]
        if start <= t < end if start < end else t >= start or t < end:
            return "delay"
    return "send"
