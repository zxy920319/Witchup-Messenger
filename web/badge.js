import {statusAt} from "./live.js";

const path = /^witchup\/v1\/(agents|services)\/[^/+#\0]+\/status$/;
const states = {
  agents: ["busy", "running", "idle", "failed", "recovered"],
  services: ["up", "down", "failed", "degraded", "recovered"],
};

// Both the lab and the reader use the five fields in broker/README.md.
// Only public names and effective states cross the display boundary.
export function badgeSummary(observations, now = Date.now()) {
  const rows = [];
  let active = 0, faults = 0, unknown = 0;
  for (const [topic, value] of observations) {
    const kind = path.exec(topic)?.[1];
    if (!kind) continue;
    const state = statusAt(value, now);
    if (!states[kind].includes(state) || typeof value.observed_at !== "string" ||
        /[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u.test(value.display_name)) {
      unknown++;
      continue;
    }
    const fault = ["failed", "down", "degraded"].includes(state);
    if (fault) faults++;
    if (kind === "agents" && !fault) {
      if (state !== "busy" && state !== "running") continue;
      active++;
    }
    rows.push({name:value.display_name, state, fault});
  }
  rows.sort((a,b) => Number(b.fault) - Number(a.fault));
  return {active, faults, unknown, rows};
}

// A dedicated MQTT.js connection with clean sessions and resubscribe:false.
// The caller owns transport, consent and teardown. No publish path.
export function watchBadge(client, topics, draw) {
  const scope = [...new Set(topics)];
  if (!scope.length || scope.some(t => typeof t !== "string" || !path.test(t))) {
    throw Error("Expected exact v1 status topics");
  }
  let generation = 0, reading = false, granted = false, timer;
  const samples = new Map();
  function render() {
    clearTimeout(timer);
    const now = Date.now();
    let next = Infinity;
    for (const v of samples.values()) {
      if (!v) continue;
      const end = Date.parse(v.observed_at) + v.ttl_seconds * 1000;
      if (end > now) next = Math.min(next, end);
    }
    if (Number.isFinite(next)) timer = setTimeout(render, next - now);
    draw(badgeSummary(samples, now));
  }
  function clear() {
    generation++;
    granted = reading = false;
    clearTimeout(timer);
    samples.clear();
    draw(null);
  }
  function connect() {
    clear();
    const id = generation;
    reading = true;
    for (const topic of scope) samples.set(topic, null);
    client.subscribe(scope, {qos:1}, (err, grants) => {
      if (id !== generation) return;
      if (err || !scope.every(t => grants?.some(g => g.topic === t && [0,1].includes(g.qos)))) {
        clear();
        return;
      }
      granted = true;
      render();
    });
  }
  function message(topic, bytes) {
    if (!reading || !samples.has(topic)) return;
    if (!bytes.length) {
      samples.set(topic, null);
    } else {
      let value;
      try { value = JSON.parse(bytes.toString()); } catch { return; }
      const kind = path.exec(topic)[1];
      if (!states[kind].includes(statusAt(value)) || typeof value.observed_at !== "string") return;
      const last = samples.get(topic);
      if (last && Date.parse(last.observed_at) >= Date.parse(value.observed_at)) return;
      samples.set(topic, value);
    }
    if (granted) render();
  }
  client.on("connect",connect);
  client.on("message",message);
  client.on("close",clear);
  client.on("offline",clear);
  if (client.connected) connect();
  else clear();
  return () => {
    client.off("connect",connect);
    client.off("message",message);
    client.off("close",clear);
    client.off("offline",clear);
    clear();
    if (client.connected) client.unsubscribe(scope);
  };
}
