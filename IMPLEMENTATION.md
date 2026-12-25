# WuMode Messenger implementation guide

> Historical design snapshot. See [current ownership](README.md) and [RP4 operations](production/README.md) before making changes.

Planning baseline · 15 December 2026 · [Board IDs and prerequisites](PLAN.md)

The first end-to-end milestone is a Waste Watch collection on the Hub calendar. One evening reminder reaches the selected household displays and phone. A restart cannot create a second reminder. At midnight the notice expires while the calendar entry remains.

## Ownership and deployment

| Component | Owns | Handoff |
|---|---|---|
| WuMode Hub | Calendar, recurrence, time zones, eligibility, pending reminder jobs and UI | Submit due occurrences and revisions. Render Messenger history and preferences. |
| WuMode Messenger | MQTT, secure WebSockets, notification state, routing and delivery | Return durable receipts. Publish scoped revision changes and expose current state. |
| WuMode Home | Collection dates, observations, walk completion and physical execution | Supply schedule inputs and current facts. Resolve obsolete alerts. |
| WuMode Assistant, future | Recommendations and interpretation of replies | Request a decision and report its outcome after Home validates it. |

The Messenger board tracks integration contracts and tests. Hub owns changes to its worker and UI. Home owns changes to its collectors. Keep these changes independently releasable.

## 01 · Real-time infrastructure

Keep Mosquitto on RP4 alongside Hub. Give it a dedicated Compose deployment and stable private endpoint. The existing SwitchBot bridge becomes an independent client. Preserve its network alias during transition. Keep credentials, broker data and database backups outside Git. Test the planned RP5 Home Assistant move by disconnecting a simulated remote client. Other clients must continue working.

Start with the isolated broker and topic registry in parallel. Verify legacy client access, deny cross-project subscriptions and reject unauthorized publishing. Trial MQTT over WSS with revocable access. Decide on a gateway only after testing browser isolation and credential renewal. Revisit an SDK after comparing client examples.

For board moves, save over HTTP and broadcast committed revisions. Refetch on gaps or reconnect. Drop stale events and keep drag previews transient. Retain compact, expiring agent and service status snapshots. Only explicit notification requests enter notification history.

## 02 · Durable notification service

Build a separate RP4 service. Start with SQLite on persistent storage, then measure write volume and retention before choosing longer-term storage. An authenticated producer can submit scheduled or event-driven requests. Derive its identity from credentials and validate audience scope. This proposed payload represents a single reminder.

```json
{
  "version": 1,
  "source": "witchup-hub",
  "type": "waste-watch.collection.reminder",
  "audience": "household",
  "key": "calendar/item-42/occurrence-16/reminder-1",
  "revision": 1,
  "priority": "normal",
  "title": "Recycling tomorrow",
  "message": "Put out the green bin tonight.",
  "expires_at": "2026-12-16T00:00:00Z",
  "actions": []
}
```

1. Authenticate and validate the request. Uniquely identify it by source, audience and key. Include the reminder slot so two reminders for one event remain distinct.
2. Commit the notification, recipient state and queued work together. Return the notification ID after commit. A matching retry returns the same ID. Reject a changed payload at the same revision. Record cancellation revisions even when they arrive first.
3. Track each destination separately. Use stable provider IDs when supported. Retry transient errors with bounded backoff. Stop after expiry, cancellation or resolution. For ambiguous timeouts, reconcile provider state where possible and surface uncertainty where retries could duplicate a send.
4. Track read, acknowledged and dismissed per recipient. Source resolution and expiry apply to the notice itself. Dismissing on a phone clears that user's supported displays without completing a task or dismissing another person's reminder.
5. Publish scoped change IDs and revisions. Recover missed changes from the authenticated active list. Bound history and attempt retention, preserve deduplication records through the retry window and test restore with synthetic data.

## 03 · Channels and preferences

Evaluate audience and device privacy before preferences. Apply source, type, priority, local quiet hours and enabled channels. Recheck eligibility before a delayed send. Escalate only under an explicit rule while unacknowledged and unexpired.

| Destination | Acceptance check |
|---|---|
| MagicMirror | Show eligible household content only. Rebuild active notices after restart. Retry optional wake separately. |
| Mobile push | Use a stable tag and remaining lifetime. A failed phone attempt leaves successful displays alone. |
| Home Assistant | Update or dismiss a persistent notice by stable ID. A disconnected RP5 cannot block other routes. |
| Hub and desktop | Show unread counts, history and preferences. Verify desktop opt-out and reconciliation across sessions. |

Report provider acceptance separately from human acknowledgement. Document which destinations cannot retract previously displayed messages. Test direct agent completion and service recovery without creating calendar events.

## 04 · Calendar integration and migration

Hub's current `internal/adapters/postgres/project_calendar.go` links `calendar_reminders` to `outbox_jobs` under `calendar.reminder` and filters for `local-preview`. Preserve the preview path. Add explicit Messenger opt-in and update Hub's read model so enabled reminders remain visible. Never replay historical previews.

Hub computes due times in the event time zone and sends UTC instants. Persist a stable occurrence and reminder identity across retries. If an edit replaces the underlying reminder ID, cancel the old identity explicitly. Keep pending jobs until durable acceptance or expiry. Test both clock changes, stale edits, lost receipts and cancellation during downtime.

**Waste Watch first.** Import dates into Hub and compare the old worker's evening schedule against simulated Messenger deliveries. Exercise a non-collection night, corrected date, midnight expiry and an exhausted calendar. Keep calendar maintenance alerts separate from bin reminders.

**Dog Walk second.** Keep observations in Home. Check completion before sending. If status is unavailable, retry within the useful window and surface uncertainty. When a walk finishes, resolve active notices. Test phone, mirror and wake failures independently. Dismissal alone never records a walk.

**Cutover.** Use fake destinations during comparison. Switch one source at a time with a single active sender. Record the last dispatched occurrence and pending attempts. If results diverge, pause new sends, reconcile in-flight IDs and resume the legacy sender only for unsent occurrences. Check queue age, failures, duplicate suppression and expired drops without logging private message bodies. Rehearse restore and rollback before live rollout.

## 05 · Future interactive notifications

Reserve optional action IDs and labels now. Leave execution disabled until A1 and A2. A recommendation may offer pause heating, remind later or ignore. Authenticate the respondent, verify the allowed choice, recipient, expiry and revision, then atomically record the first valid decision. Forward it to the registered origin and update every device.

Simulate two simultaneous replies, a closed window, revoked permission, a lost response and execution failure. Assistant requests execution through Home, which rechecks the current situation. Messenger relays success, failure or unknown outcome. An accepted reply alone never proves that heating changed. Approval requests remain subject to the originating service's authorization rules.
