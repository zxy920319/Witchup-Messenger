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
  if (!observation || observation.version !== 1 ||
      Object.keys(observation).length !== 5 ||
      typeof observation.display_name !== "string" || !observation.display_name.trim() ||
      observation.display_name.length > 64 ||
      !Number.isInteger(observation.ttl_seconds) || observation.ttl_seconds < 1 ||
      observation.ttl_seconds > 3600 ||
      !/T\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)$/.test(observation.observed_at) ||
      !["running","idle","busy","failed","recovered","up","down","degraded"].includes(observation.state))
    return "unknown";
  const start = Date.parse(observation.observed_at);
  return start <= now && now < start + observation.ttl_seconds * 1000 ? observation.state : "unknown";
}
