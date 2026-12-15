import test from "node:test";
import {EventEmitter} from "node:events";
import assert from "node:assert/strict";
import {followChanges,statusAt} from "../web/live.js";

test("refetch after reconnect, gaps and revision-preserving user changes",async()=>{
  const client = new EventEmitter();
  client.subscribe = (topic,options,cb)=>cb(null,[{qos:1}]);
  let reads = 0;
  const stop = followChanges(client,"mine",()=>reads++);
  client.emit("connect");
  for (const seq of [1,1,3,2,4]) client.emit("message","mine",JSON.stringify({revision:1,seq}));
  client.emit("message","other",'{"seq":5}');
  client.emit("connect");
  await Promise.resolve();
  assert.equal(reads,5);
  stop();
  client.emit("connect");
  await Promise.resolve();
  assert.equal(reads,5);
});

test("stale service observation becomes unknown and fresh state recovers",()=>{
  const status = {version:1,display_name:"Demo",observed_at:"2026-01-01T10:00:00Z",ttl_seconds:60,state:"busy"};
  const start = Date.parse(status.observed_at);
  assert.equal(statusAt(status,start+59999),"busy");
  assert.equal(statusAt(status,start+60000),"unknown");
  for (const invalid of [{version:2},{prompt:"private"},{ttl_seconds:-1},{state:"freeform"}])
    assert.equal(statusAt({...status,...invalid},start),"unknown");
  assert.equal(statusAt({...status,observed_at:new Date(start+65000).toISOString(),state:"idle"},start+66000),"idle");
});
