# Private deployment rehearsal

Start with `python -m deploy.rehearse` from the repository root. This uses a
temporary CA certificate, synthetic clients and a fresh database. It cannot
establish compatibility with the actual RP4 network or phone.

## Staging configuration

1. Set PRIVATE_DIR to an absolute path outside Git. Put cert.pem, key.pem,
   passwords (Mosquitto password file) and acl under its broker directory.
   Restrict read access to the broker account. The certificate must cover
   the broker DNS alias used by Messenger and the private client hostname.
   Use separate credentials per producer, browser session, service and device.
   Restrict read and write topics per the [registry](../broker/README.md).
2. Place service.json and ca.pem under the messenger subdirectory, readable
   by UID 10001. Start with paused true. Configure mqtt with host, port 8883,
   user, password and ca set to /run/private/ca.pem. Grant the publisher write
   access to witchup/v1/services/messenger/status and individual authorized
   notice topics. Use an external secret store or restricted host files.
3. Validate with `docker compose -f deploy/compose.yaml config --quiet`.
   Use a dedicated project and fresh volumes. Run exactly one Messenger
   process per database. The API binds to host loopback. Terminate TLS and
   limit request rates at the authenticated Hub proxy. Broker ports default
   to loopback. Select a private interface only after confirming firewall,
   WSS certificate trust, grants and revocation tests.
4. Inventory the current bridge network, actual alias, topics, auth and TLS
   compatibility before moving any clients. Set BROKER_ALIAS accordingly.
   The alias belongs to this Compose network. Join clients explicitly during
   migration. Avoid duplicate DNS aliases while both brokers run. Keep the
   old broker available for rollback. Never expose the lab password file.
5. Check GET /v1/metrics with operator credentials. Remove paused only in a
   separate simulation environment with fake destinations until all mappings
   and safe recovery have been verified. Restart to pick up configuration.
   Observe queue age, failures, duplicate counts, expired drops, uncertain
   attempts, database size and write rates.

## Restore and cutover

- Back up SQLite using `python -m deploy.backup SOURCE DESTINATION` on a host
  with access to the database and WAL. Use a new protected destination. Keep
  snapshots and broker persistence outside Git. Verify restore into a fresh
  directory with no stale WAL or SHM files. Never overwrite an open database.
  Back up Mosquitto data on a clean stop before changing its deployment.
- Keep all senders paused during restore. Reconcile requests accepted since
  the snapshot and every pending destination against external evidence.
  A stale backup may contain pending sends that already succeeded. Restoring
  a database alone cannot prove non-delivery. Use the operator exception
  endpoints for uncertain attempts. Check [cutover.py](../examples/cutover.py)
  for an offline comparison of eligible and attempted destination pairs.
- Expired or closed bodies are pruned after 30 days, deduplication identities
  after 90 days and old change records after one day. Keep producer retries
  inside that window. Closed attempts are pruned after seven days. Resolve
  outstanding decisions promptly, as pending outcomes preserve the notice.
- Compare Waste Watch with
  `python -m examples.compare_waste PATH_TO_HOME/waste-watch/core.py`.
  Run only against a trusted checkout. This calls the legacy functions with
  synthetic dates. Check real dates separately before cutover. Unknown dates
  require calendar maintenance. Never convert historical local previews.
- Record the final legacy occurrence, pending work and provider evidence.
  Pause legacy first, enable one source and confirm one delivery per eligible
  destination. If results diverge, pause new submissions and workers, resolve
  in-flight IDs, then resume legacy only for proven unsent destinations.
  If a legacy sender cannot target individual destinations, hold partial
  occurrences for reconciliation. Repeat separately for Dog Walk after
  verifying live status and resolution. A dismissal cannot record completion.

## Disposable Docker runs

Run the broker and service rehearsals on a local Docker daemon. Each run holds a private lock in ~/.witchup/rehearsals and labels its test resources with product, purpose, run and temporary status. On the next run, unlocked markers identify interrupted tests. Cleanup only targets matching labels. Do not copy these markers to other machines or reuse rehearsal resources for production.

Run python -m test.docker_cleanup to check parallel isolation, failure and interrupted-run recovery. The check creates temporary volumes. Production Compose, persistent data and backup archives are outside this cleanup.
