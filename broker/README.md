# MQTT lab and v1 topic registry

Run `python broker/verify.py` from the repository root with Python 3 and Docker
Compose v2 or newer. Each run creates a unique project, replaces the container
with its data volume attached, then removes that project and volume. The broker
has only loopback networking. All clients run inside it. The predictable fixture
passwords are for this lab only. Never expose this configuration on a network.

## Topics

Use MQTT 5, QoS 1 and UTF-8 JSON. Each placeholder is a single opaque ID.
Grant access to concrete IDs only. Use a new version prefix for breaking changes.

| Topic | Publisher → reader | Retain | Payload and recovery |
| --- | --- | --- | --- |
| `witchup/v1/projects/{project}/board/revision` | Hub → project members | No | `{"revision":42}` after HTTP commit. Ignore old or duplicate revisions. Refetch on gaps and reconnect. |
| `witchup/v1/projects/{project}/board/preview` | Hub → project members | No | `{"card":"demo"}` transient drag hint. Never persist or apply as a committed move. |
| `witchup/v1/services/{service}/status` | Service monitor → operators | Yes | Latest health observation. |
| `witchup/v1/agents/{agent}/status` | Agent monitor → operators | Yes | Latest activity observation, excluding task contents. |
| `witchup/v1/users/{user}/notices` | Messenger → individual recipient | No | `{"seq":5,"id":"opaque","revision":2}`. Refetch active state and history. Per-recipient changes can share a source revision. |

Status example: `{"state":"up","observed_at":"2026-12-15T12:00:00Z","ttl_seconds":60}`.
Set MQTT Message Expiry Interval to the remaining lifetime in seconds. Readers
treat missing or expired observations as unknown, including cached observations.
No topic here creates notification history.

The lab ACL limits delivery and publication. Mosquitto may acknowledge a wildcard
subscription while filtering unauthorized messages. The test checks actual
delivery using a retained probe and an authorized control reader. Retain flags
and payload schemas are publisher responsibilities. The ACL does not enforce them.

See the [Messenger service guide](../SERVICE.md) for API usage and the deployment rehearsal.
