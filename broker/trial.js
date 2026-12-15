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
const sessions = new Map();
function grant(project) {
  const session = {project, username:randomUUID(),password:randomUUID(),cookie:randomUUID()};
  sessions.set(session.cookie,session);
  return session;
}
const first=grant("alpha"), second=grant("alpha"), beta=grant("beta"), replacement=grant("alpha");
function publish(revision, path=topic) {
  const event={version:1,event_id:randomUUID(),source:"witchup-hub",
    committed_at:new Date().toISOString(),project:path.split("/")[3],
    card:"demo",column:state.column,position:0,revision};
  docker("exec",name,"mosquitto_pub","-u","hub","-P","fixture-hub",
    "-t",path,"-m",JSON.stringify(event),"-q","1");
}
let state = {revision:0, column:"todo"};
const server = createServer((req,res)=>{
  const session=sessions.get(req.headers.cookie?.replace(/^session=/,""));
  if (!session) return res.writeHead(403).end();
  if(req.url==="/session") return res.writeHead(200,{"Cache-Control":"no-store"}).end(JSON.stringify({
    username:session.username,password:session.password,project:session.project
  }));
  if(req.url === "/board"){
    if(session.project!=="alpha") return res.writeHead(403).end();
    if(req.method === "POST"){
      if(Number(req.headers["if-match"]) !== state.revision) return res.writeHead(409).end();
      const column=req.headers["x-column"];
      if(!["done","review"].includes(column)) return res.writeHead(422).end();
      state = {revision:state.revision+1,column};
      publish(state.revision);
    }
    return res.end(JSON.stringify(state));
  }
  if(req.url === "/mqtt.js") return res.end(readFileSync("node_modules/mqtt/dist/mqtt.min.js"));
  if(req.url === "/board.js") return res.writeHead(200,{"content-type":"text/javascript"}).end(readFileSync("web/board.js"));
  res.end(`<!doctype html><script src="/mqtt.js"></script>
    <style>section{display:inline-block;vertical-align:top;width:200px;height:120px;border:1px solid}</style>
    <section id="todo">Todo<div draggable="true" id="card">Example task</div></section>
    <section id="review">Review</section><section id="done">Done</section><main></main>`);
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
  const acl = [...sessions.values()].map(s=>"user "+s.username+"\ntopic read witchup/v1/projects/"+s.project+"/board/revision\n").join("\n");
  writeFileSync(join(dir,"acl"),"user hub\ntopic write witchup/v1/projects/+/board/revision\n\n"+acl);
  function rotate(){
    const accounts=[...sessions.values()].map(s=>s.username+":"+s.password).join("\n");
    writeFileSync(join(dir,"accounts"),"hub:fixture-hub\n"+accounts+"\n");
  }
  rotate();
  docker("run","-d","--rm","--name",name,"-p","127.0.0.1::9001","-v",dir+":/lab:ro",
    "--entrypoint","sh","eclipse-mosquitto@sha256:75d6662dee52c947dc9dd9c29f1d8d7ffef78ddaf38001caa09755681e8bbc98","-ec",
    'umask 077; cat /lab/accounts > /tmp/pass; mosquitto_passwd -U /tmp/pass; chown mosquitto /tmp/pass; exec mosquitto -c /lab/broker.conf');
  started = true;
  const url = "wss://"+docker("port",name,"9001/tcp")+"/mqtt";
  server.listen(0,"127.0.0.1");
  await once(server,"listening");
  browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge",
    args:["--ignore-certificate-errors-spki-list="+pin]});
  async function open(session) {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    const origin="http://127.0.0.1:"+server.address().port;
    await page.context().addCookies([{url:origin,name:"session",value:session.cookie,httpOnly:true,sameSite:"Strict"}]);
    await page.goto(origin);
    await page.evaluate(async url=>{
      const {username,password,project}=await (await fetch("/session")).json();
      const {followBoard,validMove} = await import("/board.js");
      window.events = [];
      const board = followBoard(()=>fetch("/board").then(r=>r.json()),s=>{
        document.querySelector("main").textContent=s.column;
        document.getElementById(s.column).append(document.querySelector("#card"));
        window.revision=s.revision;
      });
      window.save=async (column,version=window.revision)=>{
        const r=await fetch("/board",{method:"POST",headers:{"if-match":String(version),"x-column":column}});
        if(!r.ok) await board.reconnect();
        return r.status;
      };
      for (const section of document.querySelectorAll("section")){
        section.ondragover=e=>e.preventDefault();
        section.ondrop=e=>{e.preventDefault();window.save(section.id)};
      }
      window.client = mqtt.connect(url,{username,password,reconnectPeriod:0,protocolVersion:5});
      client.on("error",err=>window.failure=err.code);
      client.on("message",(path,data)=>{
        events.push(path);
        const event=JSON.parse(data.toString());
        if(validMove(event,project) && project==="alpha") board.changed(event);
      });
      client.on("connect",()=>client.subscribe("witchup/v1/#",async err=>{
        if(err) throw err;
        if(project==="alpha") await board.reconnect();
        window.ready=true;
      }));
    },url);
    await page.waitForFunction(()=>window.ready || window.failure);
    return page;
  }
  const a=await open(first), b=await open(second), other=await open(beta);
  await a.dragAndDrop("#card","#done");
  for(const p of [a,b]) await p.waitForSelector("#done #card");
  assert.equal(await a.evaluate(()=>save("review",0)),409);
  for(const p of [a,b]) assert.equal(await p.textContent("main"),"done");
  publish(1);
  const saves=await Promise.all([a.evaluate(()=>save("review",1)),b.evaluate(()=>save("done",1))]);
  assert.deepEqual(saves.sort(),[200,409]);
  for(const p of [a,b]){
    await p.waitForFunction(()=>window.revision===2);
    assert.equal(await p.textContent("main"),state.column);
  }
  publish(1,topic.replace("alpha","beta"));
  await other.waitForFunction(()=>events.length>0);
  assert.deepEqual(await other.evaluate(()=>events),[topic.replace("alpha","beta")]);
  await b.close();
  state={revision:4,column:"review"};
  publish(4);
  await a.waitForFunction(()=>window.revision===4);
  const c=await open(second);
  assert.equal(await c.textContent("main"),"review");
  console.log("PASS direct MQTT/WSS, project filtering, commit, rejected save, gap and reconnect");
  // The issuer's expiry job removes the account even if the browser stays online.
  const expiresAt=Date.now()+250;
  await delay(Math.max(0,expiresAt-Date.now()));
  sessions.delete(first.cookie);
  rotate();
  docker("exec",name,"sh","-ec","umask 077; cat /lab/accounts >/tmp/next; mosquitto_passwd -U /tmp/next; chown mosquitto /tmp/next; mv /tmp/next /tmp/pass");
  docker("kill","-s","HUP",name);
  await delay(500);
  assert.equal(await a.evaluate(async()=> (await fetch("/session")).status),403);
  assert.equal(await a.evaluate(()=>new Promise(resolve=>{
    setTimeout(()=>resolve("timeout"),4000);
    client.once("error",err=>resolve(err.code));
    client.reconnect();
  })),135);
  const fresh=await open(replacement);
  assert.equal(await fresh.evaluate(()=>window.ready),true);
  state={revision:5,column:"done"};
  publish(5);
  for(const p of [fresh,c]) await p.waitForFunction(()=>window.revision===5);
  await delay(500);
  assert.deepEqual(await a.evaluate(()=>[window.revision,client.connected]),[4,false]);
  assert.equal(await other.evaluate(()=>client.connected),true);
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
