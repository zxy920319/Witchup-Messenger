# Browser transport decision

Use direct MQTT 5 over WSS for the next private pilot. Run `npm ci`, then
`npm run trial` with Docker, OpenSSL and Edge (override BROWSER_CHANNEL for
Chrome). The trial pins a newly generated loopback certificate in a temporary
browser. It uses synthetic HTTP state and disposable credentials.

With Mosquitto 2.0.22, alpha received committed revisions in two isolated
browser contexts. A beta wildcard subscription received only beta traffic.
Rotating alpha's password and reloading disconnected the existing alpha client,
refused its old password and accepted the replacement. Beta stayed connected.
The trial uses one identity per project to test ACL boundaries. For deployment
issue a unique principal per session, restrict topics to current grants, revoke
on sign-out and renew via authenticated Hub HTTP. Repeat the test against the
deployed broker before enabling browser access. If Hub cannot provision and
revoke scoped sessions, use a gateway. Never embed a shared broker password.

Hub saves remain HTTP operations. The board helper only invalidates local
state. On failed refetch retry the snapshot before resuming the stream.
Keep browser and service clients separate for now. Browser recovery fetches
HTTP snapshots, whereas service publishers need expiry, retained state and
PUBACK handling. There is no shared SDK requirement yet.
