# WuMode Messenger

> Historical design snapshot. See [current ownership](README.md) and [RP4 operations](production/README.md) before making changes.

Planning snapshot · 15 December 2026 · Hub project MESSENGER

## Shared MQTT, live boards and service health · v2

Keep the RP4 Mosquitto service compatible with SwitchBot, host monitoring, Dog Walk, Waste Watch and MagicMirror. Reproduce the broker in isolation with synthetic credentials. Keep production secrets and broker data outside Git.

Applications authorize and persist card moves through HTTP. Messenger delivers committed changes over secure WebSockets. Ignore old revisions and reconcile gaps from the application. Test direct MQTT over WSS before deciding on a gateway. Revisit an SDK after building the examples.

Publish timestamped agent activity and service health snapshots. Treat expired observations as unknown and exclude task contents.

## Ticket map

See the [implementation guide](IMPLEMENTATION.md) for the delivery sequence and acceptance scenarios.

### 01 · Shared MQTT, live boards and service health · v2

Hub holds the full acceptance criteria and current status. IDs below are board prefixes.

| ID | Deliverable and verification | Depends on |
|---|---|---|
| 276217a1 | Isolated broker survives restart with retained data | — |
| f9c5c83d | Versioned topics distinguish snapshots from transient moves | — |
| 9a09dacb | ACL tests deny unauthorized reads and writes from read-only clients | 276217a1, f9c5c83d |
| 2e649f82 | WSS trial verifies revocation and records gateway decision | 9a09dacb |
| 1b820a3c | Two browsers converge after moves, rejected saves and reconnects | 2e649f82 |
| 62066584 | Agent and service publishers demonstrate recovery and expiry | 9a09dacb |
| 356d8f6f | B1 · Separate RP4 deployment from SwitchBot and test RP5 reconnect | 276217a1 |
| defb2362 | Rehearse restore, mixed traffic and rollback before any RP4 rollout | 1b820a3c, 62066584, 356d8f6f |

### 02 · Unified notification service · v1

| ID | Deliverable and verification | Depends on |
|---|---|---|
| 6840118b | N1 · Validate contracts and distinguish dismissal from completion | f9c5c83d |
| ddd09fa6 | N2 · Persist requests and pending deliveries atomically on RP4 | 6840118b |
| 7719916c | N3 · Retry failed destinations and reconcile devices after reconnect | ddd09fa6, 9a09dacb |

### 03 · Delivery channels and preferences · v1

| ID | Deliverable and verification | Depends on |
|---|---|---|
| 786f5640 | C1 · Enforce audience, preferences, escalation and quiet hours | 7719916c |
| 3734a4cf | C2 · Test independent MagicMirror, mobile and Home Assistant deliveries | 786f5640 |
| 76b4f770 | C3 · Connect Hub notification centre, settings and desktop | 786f5640, 2e649f82, 62066584 |

### 04 · Hub calendar and household reminders · v1

| ID | Deliverable and verification | Depends on |
|---|---|---|
| 922fb75e | H1 · Dispatch eligible Hub reminders and reconcile changes | 7719916c |
| c23ffbde | H2 · Switch Waste Watch after comparing simulated deliveries | 922fb75e, 3734a4cf |
| 96700beb | H3 · Suppress or resolve completed Dog Walk reminders | c23ffbde |

### 05 · Interactive notifications and Assistant responses · v1 · Backlog

| ID | Deliverable and verification | Depends on |
|---|---|---|
| b1edc433 | A1 · Accept one authorized response across devices | 76b4f770 |
| 892ddfe7 | A2 · Simulate the open-window heating recommendation | b1edc433 |
