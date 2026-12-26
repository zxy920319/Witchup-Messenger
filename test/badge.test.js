import test from "node:test";
import assert from "node:assert/strict";
import {EventEmitter} from "node:events";
import {badgeSummary, watchBadge} from "../web/badge.js";

const agent = "witchup/v1/agents/demo/status";
const service = "witchup/v1/services/demo/status";
const other = "witchup/v1/agents/second/status";
const sample = (name,state,at=Date.now()) => ({
  version:1, display_name:name, state, observed_at:new Date(at).toISOString(), ttl_seconds:60,
});

test("v1 public status only, faults first and idle distinct from unknown",()=>{
  const now=Date.now();
  const view=badgeSummary([
    [agent,sample("Codex","running",now)],
    [other,sample("Antigravity","busy",now)],
    [service,sample("Home","degraded",now)],
  ],now);
  assert.deepEqual([view.active,view.faults,view.unknown],[2,1,0]);
  assert.deepEqual(view.rows.map(r=>r.name),["Home","Codex","Antigravity"]);
  assert.deepEqual(badgeSummary([[agent,sample("Codex","idle",now)]],now),
    {active:0,faults:0,unknown:0,rows:[]});
  for (const v of [
    {...sample("private","busy",now),prompt:"private"},
    sample("private","up",now),sample("private","running",now+1),
    sample("private","busy",now-60000),sample("private\n","running",now),
  ]) assert.deepEqual(badgeSummary([[agent,v]],now),{active:0,faults:0,unknown:1,rows:[]});
});

test("scoped subscriptions, expiry without traffic, reconnect, late grants and revocation",t=>{
  t.mock.timers.enable({apis:["Date","setTimeout"],now:1700000000000});
  const client=new EventEmitter();
  const grants=[agent,service].map(topic=>({topic,qos:1}));
  const callbacks=[];
  let view;
  client.subscribe=(topics,opts,ack)=>{
    assert.deepEqual(topics,[agent,service]);
    assert.deepEqual(opts,{qos:1});
    callbacks.push(ack);
  };
  const emit=(path,state,at)=>client.emit("message",path,Buffer.from(JSON.stringify(sample("Tool",state,at))));
  assert.throws(()=>watchBadge(client,["witchup/v1/agents/+/status"],()=>{}));
  const stop=watchBadge(client,[agent,service],v=>view=v);
  client.emit("connect");
  client.emit("close");
  client.emit("connect");
  emit(agent,"busy");
  callbacks[0](null,grants);
  assert.equal(view,null);
  callbacks[1](null,grants);
  emit(other,"failed");
  emit(service,"up",Date.now()-59000);
  emit(agent,"failed",Date.now()-100);
  emit(agent,"busy");
  assert.deepEqual([view.active,view.faults,view.unknown],[1,0,0]);
  t.mock.timers.tick(1000);
  assert.deepEqual([view.active,view.unknown],[1,1]);
  client.emit("offline");
  emit(service,"down");
  assert.equal(view,null);
  client.emit("connect");
  callbacks[2](null,grants);
  assert.deepEqual([view.active,view.unknown],[0,2]);
  emit(service,"recovered");
  emit(agent,"idle");
  assert.deepEqual(view.rows.map(r=>r.state),["recovered"]);
  client.emit("message",service,Buffer.alloc(0));
  assert.equal(view.unknown,1);
  client.emit("connect");
  callbacks[3](null,[grants[0],{topic:service,qos:128}]);
  emit(agent,"busy");
  assert.equal(view,null);
  stop();
  assert.equal(client.listenerCount("message"),0);
});
