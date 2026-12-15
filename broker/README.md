# MQTT lab and v1 topic registry

Run `python broker/verify.py` from the repository root with Python 3 and Docker
Compose v2 or newer. Each run creates a unique project, replaces the container
with its data volume attached, then removes that project and volume. The broker
has only loopback networking. All clients run inside it. The predictable fixture
passwords are for this lab only. Never expose this configuration on a network.

## Topics

The private owner gateway also uses `witchup/v1/users/{user}/board` for
coalesced invalidations after owner writes. Only the server subscribes. It
forwards opaque cursors through an authorized change wait and the client
reloads the HTTP snapshot. These signals never contain card text or positions.

Use MQTT 5, QoS 1 and UTF-8 JSON. Each placeholder is a single opaque ID.
Grant access to concrete IDs only. Use a new version prefix for breaking changes.

| Topic | Publisher → reader | Retain | Payload and recovery |
| --- | --- | --- | --- |
| `witchup/v1/projects/{project}/board/revision` | Hub → project members | No | Publish the move below after HTTP commit. Ignore old or duplicate revisions. Refetch on gaps and reconnect. |
| `witchup/v1/projects/{project}/board/preview` | Hub → project members | No | `{"card":"demo"}` transient drag hint. Never persist or apply as a committed move. |
| `witchup/v1/services/{service}/status` | Service monitor → operators | Yes | Latest health observation. |
| `witchup/v1/agents/{agent}/status` | Agent monitor → operators | Yes | Latest activity observation, excluding task contents. |
| `witchup/v1/users/{user}/notices` | Messenger → individual recipient | No | `{"seq":5,"id":"opaque","revision":2}`. Refetch active state and history. Per-recipient changes can share a source revision. |

For example, the committed move on the alpha board has this exact shape.

```json
{"version":1,"event_id":"move-42","project":"alpha","source":"witchup-hub",
 "committed_at":"2026-12-15T12:00:00Z","card":"demo","column":"done","position":0,"revision":42}
```

Use an opaque event ID, zero-based position and increasing positive board revision.
Check the project against the subscribed topic. The browser validates the shape
before refetching the authoritative HTTP snapshot. See [board.js](../web/board.js).

Status example

```json
{"version":1,"display_name":"Messenger","state":"up","observed_at":"2026-12-15T12:00:00Z","ttl_seconds":60}
```

Allow only these five fields. TTL is 1–3600 seconds. Agent states are idle,
busy, running, failed and recovered. Service states are up, down, degraded,
failed and recovered. Supply a public display label only.
Set MQTT Message Expiry Interval to the remaining lifetime in seconds. Readers
treat missing or expired observations as unknown, including cached observations.
No topic here creates notification history.

The lab ACL limits delivery and publication. Mosquitto may acknowledge a wildcard
subscription while filtering unauthorized messages. The test checks actual
delivery using a retained probe and an authorized control reader. Retain flags
and payload schemas are publisher responsibilities. The ACL does not enforce them.

## Compatibility inventory

The published RP4 baseline records switchbot-mosquitto 2.1.2 in Docker,
authenticated persistent MQTT on loopback 1883 and private Tailscale forwarding.
No WSS or ACL directive was seen in the main configuration. Confirm effective
includes, mounts, alias, startup order and permissions on RP4 before rollout.
The lab and deployment rehearsal pin the RP4 registry digest for Mosquitto
2.1.2. Docker selects the native platform image from that manifest. On RP4
the broker uses the switchbot-net network, restart policy unless-stopped,
and mounts at /mosquitto/config, /mosquitto/data and /mosquitto/log. Confirm
client DNS resolution separately before any live migration. The lab starts via Compose,
binds its config and ACL read-only, writes credentials to tmpfs and persists
/mosquitto/data in a dedicated volume. It never mounts RP4 files.

| Existing group | Compatibility check before switching |
| --- | --- |
| SwitchBot | Confirm existing alias and port. Restart the bridge independently and observe state traffic without device commands. |
| Host monitoring | Check retained telemetry under `rp4/hosts/{node}/#` after subscribers reconnect. Preserve freshness and per-node grants. |
| Dog Walk | Preserve QoS 1 requests under `rp4/dog_walk/review/request` and unretained responses under `rp4/dog_walk/review/response/{request_id}`. |
| Waste Watch | Compare evening schedule, corrected collection date and midnight removal with the legacy HA and mirror outputs. Leave the live sender untouched. |
| MagicMirror | Rebuild household-only cards after a restart. Confirm dismissals remove the original tag and wake failures cannot duplicate cards. |

Keep existing topic names unchanged. The deployment rehearsal uses a synthetic
SwitchBot namespace. It exercises private TLS and WSS, and does not establish
support for a plaintext-only client. See the [service guide](../SERVICE.md).
