# Browser transport decision

Use direct MQTT 5 over WSS for the next private pilot. Run `npm ci`, then
`npm run trial` with Docker, OpenSSL and Edge (override BROWSER_CHANNEL for
Chrome). The trial pins a newly generated loopback certificate in a temporary
browser. It uses synthetic HTTP state and disposable credentials.

With Mosquitto 2.0.22, two isolated alpha browser sessions converged after a
drag, a rejected save and concurrent saves. A beta wildcard subscription received
only beta traffic. Each session fetched a unique random MQTT principal using a
temporary HTTP-only cookie. An issuer-side expiry job removed one principal and
reloaded the password file. Its active connection closed, reconnect failed and
a fresh session succeeded. The other alpha session and beta stayed connected.
Expiry depends on timely issuer cleanup. A gateway could validate the Hub
session on each connection and enforce deadlines centrally, at the cost of
an additional deployment and failure point. For deployment
issue a unique principal per session, restrict topics to current grants, revoke
on sign-out and renew via authenticated Hub HTTP. Repeat the test against the
deployed broker before enabling browser access. If Hub cannot provision and
revoke scoped sessions, use a gateway. Never embed a shared broker password.

Hub saves remain HTTP operations. The board helper only invalidates local
state. On failed refetch retry the snapshot before resuming the stream.
Keep browser and service clients separate for now. Browser recovery fetches
HTTP snapshots, whereas service publishers need expiry, retained state and
PUBACK handling. There is no shared SDK requirement yet.
