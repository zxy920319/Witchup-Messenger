# RP4 deployment

This directory records the first private installation. The setup and source
patch scripts are one-time operations, not ordinary release commands. Never
commit the deployment directory or print credentials. Keep a single active
writer for each sender and one API process per database.

* Install the ARM64 Dockerfile image as witchup:messenger-rp4-2. Place compose.yaml,
  init.py, control.py and the two backup units under ~/witchup-messenger (0700).
  Copy deploy/compose.yaml there as base.yaml and deploy/broker.conf unchanged.
  init.py creates credentials, local TLS and a paused service. Renew the
  self-signed broker certificate and service trust together before its one-year expiry.
* Create /config/witchup-messenger inside HA with mode 0700 and a socket
  subdirectory owned by UID 10001, mode 0700. Install the newly generated Home
  producer credential there as producer, root-only mode 0400. Use the existing
  HA client. No extra HA token or network listener is required. Install
  home_bridge.py and senders.py there. Store the dedicated switch entity ID in
  screen-entity and optional personalized reminder title in walk-title, both
  root-only. Enable rp4-messenger-home.service as a
  user unit. A probe over the socket checks service availability without a wake.
* Only the dedicated broker and API listen on loopback. Keep the existing IoT
  broker, screen controls and SwitchBot clients on their original network.
  Mount private/hub read-only at /run/messenger in Hub Core. The owner proxy
  allows the user API only. The Home inbox polls every 30 seconds for recovery.
  Run gateway_access.py with /service and /broker mapped to the private service
  and broker folders after calendar_access.py, reload broker ACLs and restart
  Messenger to enable owner-only MQTT cursors via authenticated HTTP. No browser
  receives service credentials. Interactive actions stay disabled.
* Validate Compose, start paused, verify restore, then run control.py enable
  with UID 10001 and only private/messenger mounted read-write as /run/private.
  Restart Messenger. Check metrics from inside the service with
  `docker compose exec -T messenger python - metrics <control.py`.
  Confirm broker TLS and a cancellation-only replay before routing traffic.
* With Home workers quiesced outside reminder windows, home_patch.py install
  inside HA checks the original three hashes, backs up the files under
  /config/witchup-messenger/baseline and verifies replacements. Restart the
  two workers and reconnect the mirror reader. Home initially owns both schedules.
  Preserve these changes during later Home releases. Never replay old previews.
* For the calendar handoff, pipe collections_feed.py from Home directly to
  calendar_access.py on RP4 with private/hub at /hub and private/messenger at
  /service. This provisions Hub as a producer, permits explicit desktop opt-in,
  and enables phone delivery for collections. Restart Messenger. Create the
  root-only /config/witchup-messenger/hub-collections flag before starting
  the calendar-enabled Hub. Compare pending jobs, due times, deadlines and
  labels with Home. The import is a snapshot for the current year. Schedule
  corrections require reconciling existing Hub entries and pending jobs.
  Never remove the flag while Hub can still deliver collection jobs.
* Hub owns collection scheduling after handoff. Its ordinary at-start
  reminders use a private audience with no household routes. Dog Walk uses
  Home's live session records, skips ongoing walks and resolves completed
  walks. Phone notifications already delivered cannot be recalled here.
* Backups use the private backups directory owned by 10001. Install the user
  service and timer after testing the restore. Snapshots stay on RP4 for 14 days.
  They do not cover host loss. Follow deploy/README.md for recovery. To roll back,
  stop both senders, pause and restart Messenger, reconcile all attempted
  destinations before restoring any verified legacy code, and hold partial
  occurrences. A receipt means committed, never physical display or completion.
  A disconnected phone or mirror cannot prove human receipt.
