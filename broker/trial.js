import {chromium} from "playwright-core";
import {execFileSync} from "node:child_process";
import {mkdtempSync, writeFileSync, readFileSync, rmSync, existsSync} from "node:fs";
import {randomUUID, X509Certificate, createHash} from "node:crypto";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createServer} from "node:http";
import {once} from "node:events";
import assert from "node:assert/strict";
import {setTimeout as delay} from "node:timers/promises";

const dir = mkdtempSync(join(tmpdir(), "witchup-"));
const name = "trial-" + randomUUID();
const docker = (...args) => execFileSync("docker", args, {encoding:"utf8",timeout:30000}).trim();
const topic = "witchup/v1/projects/alpha/board/revision";
const publish = (revision, path = topic) => docker("exec", name, "mosquitto_pub",
  "-u","hub","-P","fixture-hub","-t",path,"-m",JSON.stringify({revision}),"-q","1");
let state = {revision:0, column:"todo"};
const server = createServer((req,res)=>{
  if(req.url === "/board"){
    if(req.method === "POST"){
      if(Number(req.headers["if-match"]) !== state.revision) return res.writeHead(409).end();
      state = {revision:state.revision+1,column:"done"};
      publish(state.revision);
    }
    return res.end(JSON.stringify(state));
  }
  if(req.url === "/mqtt.js") return res.end(readFileSync("node_modules/mqtt/dist/mqtt.min.js"));
  if(req.url === "/board.js") return res.writeHead(200,{"content-type":"text/javascript"}).end(readFileSync("web/board.js"));
  res.end('<!doctype html><script src="/mqtt.js"></script><main></main>');
});
let browser, started;
try {
  const win = "C:/Program Files/Git/usr/bin/openssl.exe";
  execFileSync(existsSync(win)?win:"openssl",["req","-x509","-newkey","rsa:2048","-nodes",
    "-days","1","-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1",
    "-keyout","key.pem","-out","cert.pem"],{cwd:dir,stdio:"ignore"});
  const cert = new X509Certificate(readFileSync(join(dir,"cert.pem")));
  const pin = createHash("sha256").update(cert.publicKey.export({type:"spki",format:"der"})).digest("base64");
  writeFileSync(join(dir,"broker.conf"),`listener 1883 127.0.0.1
listener 9001
protocol websockets
certfile /lab/cert.pem
keyfile /lab/key.pem
allow_anonymous false
password_file /tmp/pass
acl_file /lab/acl
`);
  writeFileSync(join(dir,"acl"),readFileSync("broker/acl"));
  docker("run","-d","--rm","--name",name,"-p","127.0.0.1::9001","-v",dir+":/lab:ro",
    "--entrypoint","sh","eclipse-mosquitto:2.0.22","-ec",
    'umask 077; for u in alpha beta hub; do echo "$u:fixture-$u" >> /tmp/pass; done; mosquitto_passwd -U /tmp/pass; chown mosquitto /tmp/pass; exec mosquitto -c /lab/broker.conf');
  started = true;
  const url = "wss://"+docker("port",name,"9001/tcp")+"/mqtt";
  server.listen(0,"127.0.0.1");
  await once(server,"listening");
  browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge",
    args:["--ignore-certificate-errors-spki-list="+pin]});
  async function open(user,password="fixture-"+user) {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.evaluate(async ({url,user,password})=>{
      const {followBoard} = await import("/board.js");
      window.events = [];
      const board = followBoard(()=>fetch("/board").then(r=>r.json()),s=>{
        document.querySelector("main").textContent=s.column;
        window.revision=s.revision;
      });
      window.client = mqtt.connect(url,{username:user,password,reconnectPeriod:0,protocolVersion:5});
      client.on("error",err=>window.failure=err.code);
      client.on("message",(path,data)=>{
        events.push(path);
        if(path.includes("/"+user+"/")) board.changed(JSON.parse(data.toString()));
      });
      client.on("connect",()=>client.subscribe("witchup/v1/#",async err=>{
        if(err) throw err;
        if(user==="alpha") await board.reconnect();
        window.ready=true;
      }));
    },{url,user,password});
    await page.waitForFunction(()=>window.ready || window.failure);
    return page;
  }
  const a=await open("alpha"), b=await open("alpha"), other=await open("beta");
  const save = version=>a.evaluate(async v=>(await fetch("/board",{method:"POST",headers:{"if-match":String(v)}})).status,version);
  assert.equal(await save(0),200);
  for(const p of [a,b]) await p.waitForFunction(()=>window.revision===1);
  assert.equal(await save(0),409);
  publish(0);
  publish(1,topic.replace("alpha","beta"));
  await other.waitForFunction(()=>events.length>0);
  assert.deepEqual(await other.evaluate(()=>events),[topic.replace("alpha","beta")]);
  await b.close();
  state={revision:3,column:"review"};
  publish(3);
  await a.waitForFunction(()=>window.revision===3);
  const c=await open("alpha");
  assert.equal(await c.textContent("main"),"review");
  console.log("PASS direct MQTT/WSS, project filtering, commit, rejected save, gap and reconnect");
  docker("exec",name,"mosquitto_passwd","-b","/tmp/pass","alpha","renewed");
  docker("kill","-s","HUP",name);
  await delay(500);
  const revoked=await open("alpha");
  assert.equal(await revoked.evaluate(()=>window.failure),135);
  const fresh=await open("alpha","renewed");
  assert.equal(await fresh.evaluate(()=>window.ready),true);
  state={revision:4,column:"done"};
  publish(4);
  await fresh.waitForFunction(()=>window.revision===4);
  await delay(500);
  assert.deepEqual(await a.evaluate(()=>[window.revision,client.connected]),[3,false]);
  console.log("PASS revoked session disconnected and replacement works. Unrelated client connected:",await other.evaluate(()=>client.connected));
} catch(err) {
  if(started) console.error(docker("logs","--tail","12",name));
  throw err;
} finally {
  await browser?.close();
  server.close();
  if(started) docker("rm","-f",name);
  rmSync(dir,{recursive:true,force:true});
}


