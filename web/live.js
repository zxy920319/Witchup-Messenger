// The caller obtains a scoped MQTT.js connection from Hub.
export function followChanges(client, topic, reconcile) {
  let stopped = false, retry, last = 0;
  function refresh() {
    clearTimeout(retry);
    Promise.resolve().then(reconcile).catch(() => {
      if (!stopped) retry = setTimeout(refresh, 2000);
    });
  }
  function connect() {
    client.subscribe(topic, {qos:1}, (error, grants) => {
      if (stopped) return;
      if (error || grants?.[0]?.qos >= 128) {
        clearTimeout(retry);
        retry = setTimeout(connect, 2000);
        return;
      }
      last = 0;
      refresh();
    });
  }
  function message(path, data) {
    if (path !== topic) return;
    let change;
    try { change = JSON.parse(data.toString()); } catch { refresh(); return; }
    if (!Number.isSafeInteger(change?.seq) || change.seq <= last) return;
    last = change.seq;
    refresh();
  }
  client.on("connect",connect);
  client.on("message",message);
  if (client.connected) connect();
  return () => {
    stopped = true;
    clearTimeout(retry);
    client.off("connect",connect);
    client.off("message",message);
    if (client.connected) client.unsubscribe(topic);
  };
}

export function statusAt(observation, now = Date.now()) {
  const expiry = Date.parse(observation?.observed_at) + observation?.ttl_seconds * 1000;
  return expiry > now && typeof observation.state === "string" ? observation.state : "unknown";
}
