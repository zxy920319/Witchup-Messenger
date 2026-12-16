# Witchup Messenger pilot

For the RP4 deployment see [production operations](production/README.md).
The pilot results below describe the isolated development environment.

The service owns notification state, delivery attempts and scoped MQTT invalidations.
Hub owns the calendar and saved board state. Home owns observations and execution.
The included examples run locally without live household credentials.

## Run locally

Use Python 3.11 or newer, Node 22 or newer and Docker Compose. From the repository
root in a virtual environment run

```sh
python -m pip install -r requirements.txt
npm ci
python -m unittest discover -s test
npm test
python broker/verify.py
npm run trial
node test/centre.js
python -m deploy.rehearse
```

The two browser runs expect Edge, or set BROWSER_CHANNEL to chrome. TLS trials
use OpenSSL from PATH or Git for Windows. See the [broker lab](broker/README.md)
and [transport decision](broker/DECISION.md). Each Docker test owns a fresh
Compose project or uniquely named container. The deployment rehearsal maps
random loopback ports. No test needs an existing broker.

Run `python -m examples.demo` and open the printed loopback address for an
in-memory notification centre with a sample reminder. Stop with Ctrl+C.
Use `python -m messenger examples/lab.json` for the persistent API at
`http://127.0.0.1:8787`. All example tokens are public fixtures, and simulated
providers return acceptance without contacting devices. Use only synthetic data.

## HTTP v1

Send `Authorization: Bearer <token>` on every request. Use JSON POST bodies up
to 32 KiB. Invalid input returns 400, denied access 403, conflicting revision or
state 409, paused service 503. Persist producer jobs until a committed receipt
or expiry. Retry transport failures with exactly the same identity and body.
Reconcile 409 against the current source revision.

| Principal | Endpoint | Contract |
| --- | --- | --- |
| Producer | POST /v1/notices | Returns id, revision and state. Keyed by credential-bound source, allowed audience and occurrence key. |
| Producer | GET /v1/decisions | Pending decisions for this origin only, including the respondent and expiry. Poll and deduplicate by notice ID and revision. |
| Producer | POST /v1/outcome | Supply id and result, one of executed, rejected, failed, unknown, snoozed or ignored. Home must revalidate before execution. |
| User | GET /v1/active, GET /v1/history | Current undismissed notices or latest 250 notices, including terminal states and action outcomes. |
| User | POST /v1/state | Supply id, revision and action. Use read, acknowledged, dismissed or respond with a choice ID. |
| User | GET or POST /v1/preferences | Read or replace settings. Omitted filters allow all. Empty lists select none. |
| User | GET /v1/changes | When the gateway is enabled, return opaque board and notices cursors. Send their concatenation as X-Messenger-Cursor to wait up to 3.5 seconds. |
| Hub producer | POST /v1/board | Submit an empty object after a successful board write. The credential fixes the target user via board_user. |
| User | GET /v1/desktop | Explicit opt-in and a server-side desktop audience grant are both required. |
| Device | GET /v1/active | Route-scoped display projection after privacy and preference checks. No history or responses. |
| Operator | GET /v1/metrics, GET /v1/exceptions | Queue age, counts and up to 250 failed or uncertain destinations without notice bodies. |
| Operator | POST /v1/reconcile | Supply seq, id, revision and observed. Use accepted for confirmed acceptance or not-sent only after confirming non-delivery. |

A synthetic producer request uses a distinct key for every occurrence and slot.
Replace the example expiry with a future UTC instant when testing.

```json
{
  "version": 1, "source": "witchup-hub", "audience": "household",
  "key": "calendar/waste/2030-01-03/evening", "revision": 1,
  "type": "waste-watch.collection.reminder", "priority": "normal",
  "title": "Collection tomorrow", "message": "Put out the green bin.",
  "expires_at": "2030-01-03T00:00:00Z", "actions": []
}
```

For cancellation or resolution send only version, source, audience, key,
a higher revision and operation (`cancel` or `resolve`). This works even before
the first request. A newer upsert replaces recipient state. A decided notice
is final. Actions are arrays of unique id and label pairs, disabled by default.
Dismissing affects only the authenticated user. Provider acceptance never
acknowledges a notification or completes a task.

Example settings for a user in London

```json
{
  "channels":["mirror","phone","ha"],
  "priorities":["normal","high"],
  "sources":["witchup-hub"],
  "types":["waste-watch.collection.reminder"],
  "quiet":{"zone":"Europe/London","start":"22:00","end":"07:00","except_priorities":["high"]}
}
```

## Delivery and UI

Use [lab.json](examples/lab.json) as a structural example only. Replace every
credential outside Git. Set each route's user, permitted audiences and channel.
Remove simulate and set the HTTPS url and token for each real route. Use an HA
base URL for ha and phone, plus the HA notify service name for phone. A mirror
receiver must accept JSON containing operation, id, revision and, on send,
title, message and expires_at. A wake endpoint receives only id and operation.
Mirror and wake routes accept household content only. Never assign a shared
display to a private audience. A device can rebuild from its active endpoint.

The optional except_priorities list bypasses only quiet hours. All route and
privacy filters still apply. A route with escalate_after in seconds runs only after that delay while still
unacknowledged. Each worker reevaluates grants, preferences, quiet time and
expiry. Six attempts maximum for transient failures with delays of 5, 10, 20,
40 and 80 seconds. Set idempotent only for a destination verified to honor
stable request IDs. Ambiguous sends otherwise remain uncertain. Clear requests
use the original tag. Set retract to false for unsupported providers. Wake,
already-seen text and some phone notifications cannot be undone. HA persistent
notifications rely on a later dismiss call. Offline devices must enforce expiry.

Mount [centre.js](web/centre.js) with its CSS inside Hub. Pass an authenticated
function taking an endpoint suffix and optional POST data, as in the local demo.
Use [followChanges](web/live.js) with a scoped MQTT.js connection and
`centre.refresh`. Unsubscribe and destroy the centre on logout. The centre
also polls every 30 seconds. Desktop popups require browser permission.
Use a dedicated Hub HTTP session proxy and short-lived scoped credentials.
Never ship service tokens to a browser.

## Ticket evidence and limits

| Board prefixes | Evidence in this checkout | Remaining integration |
| --- | --- | --- |
| 276217a1, f9c5c83d, 9a09dacb | Broker persistence, topic registry, negative ACL tests | Confirm production topic inventory |
| 2e649f82, 1b820a3c, 62066584 | MQTT/WSS rotation, two browsers against an HTTP fixture, expiring health and live MQTT publisher | Hub session provisioning, actual board save hook and status producers |
| 356d8f6f, defb2362 | Dedicated Compose template, synthetic legacy traffic, RP5 client disconnect, restart, backup and rollback tests | Verify real SwitchBot alias, hardware and restore drill before rollout |
| 6840118b, ddd09fa6, 7719916c | HTTP validation, SQLite commit, replay, recovery and destination queue | RP4 storage measurements and provider reconciliation |
| 786f5640, 3734a4cf, 76b4f770 | Policy, delivery adapters, browser centre, simulated popups and receivers | Install in Hub, wire display endpoints and verify physical devices |
| 922fb75e, c23ffbde, 96700beb | Executable [outbox example](examples/calendar_bridge.py), DST, midnight, edits, Waste Watch comparisons and walk simulations | Hub schema and worker, Home facts, live comparison and single-sender cutover |
| b1edc433, 892ddfe7 | First-response transaction and [heating simulation](examples/assistant.py) | Keep disabled pending Assistant and Home integration |

These are local results. No board acceptance or production migration is implied.
See [operations](deploy/README.md) for staging and rollback.

## Optional browser delivery

Keep the existing private service configuration outside the checkout. Without a push section no new browser subscription is accepted. To opt in on a deployment, provision a VAPID P-256 pair. Mount its private PEM read-only for Messenger and set push.private_key to that absolute path. Set push.public_key to the unpadded base64url uncompressed public point, push.subject to the operator contact mailto URI and push.audiences to an object mapping each enabled user to a list of allowed audiences. Normal user grants also apply. Protect the SQLite volume and backups as sensitive data, including subscription endpoints. Never log request bodies.

On HTTPS, open Hub notifications → settings and enable this device. GET /v1/push returns publicKey and the user's hashed device IDs. POST with subscription registers the browser after explicit permission. POST with remove (the SHA-256 hex of the endpoint) deletes only that user's device and cascades queued items. HTTP 404/410 retires a subscription. Push requests use Web Push encryption, VAPID, no redirects and a count-only payload. Delivery is best effort. Failure increments push_failed without repeating an uncertain send. Verify provider acceptance separately from device display.

Notices may include project and ticket identifiers and a boolean result flag. Consecutive ticket.progress notices are silent externally unless explicitly routed. State accepts unread and snooze with choice in minutes (15, 60 or 1440, before expiry). A reminder never changes task acceptance. Preferences add inbox, projects (optional allowlist), muted (project IDs), events (type to channels, including inbox and push), and digest (optional UTC minute of day for a daily push summary). Push always requires a device subscription. Quiet hours and grants are checked again at send. Expired and read alerts do not enter a summary. Reopening the browser after revocation requires a new subscription if the provider invalidated it.
