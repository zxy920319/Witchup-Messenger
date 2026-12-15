import {chromium} from "playwright-core";
import {spawn} from "node:child_process";
import {once} from "node:events";
import assert from "node:assert/strict";

const demo = spawn(process.env.PYTHON || "python",["-m","examples.demo"],{stdio:["ignore","pipe","inherit"]});
let browser;
try {
  const url = await Promise.race([
    once(demo.stdout,"data").then(([data])=>data.toString().trim()),
    once(demo,"exit").then(()=>{throw Error("Demo failed to start");})
  ]);
  browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || "msedge"});
  const [a,b] = await Promise.all([browser.newPage(),browser.newPage()]);
  for(const p of [a,b]) {
    p.setDefaultTimeout(5000);
    await p.addInitScript(()=>{
      window.popups = [];
      window.Notification = class {
        static permission="granted";
        constructor(title,options){ this.tag=options.tag; popups.push(this); }
        close(){ this.closed=true; }
      };
    });
    await p.goto(url);
    await p.getByText("1 unread").waitFor();
  }
  await a.getByText("Mark read").click();
  await a.getByText("Delivery trace").click();
  await a.getByText(/hall accepted.*mobile accepted/).waitFor();
  const receipt=await a.locator("code").textContent();
  await a.getByText("0 unread").waitFor();
  await a.getByText("Delivery settings").click();
  const desktop = a.getByLabel("Desktop");
  assert.equal(await desktop.isChecked(),false);
  await desktop.check();
  await a.getByText("Save settings").click();
  await a.waitForFunction(()=>popups.length === 1);
  assert.equal(await a.evaluate(()=>popups[0].tag),"witchup_"+receipt);
  await a.getByText("Delivery settings").click();
  await desktop.uncheck();
  await a.getByText("Save settings").click();
  await a.waitForFunction(()=>popups[0].closed);
  await b.evaluate(()=>centre.refresh());
  await b.getByText("0 unread").waitFor();
  assert.equal(await b.evaluate(()=>popups.length),0);
  await b.getByText("Dismiss",{exact:true}).click();
  await b.getByText("No active notifications.").waitFor();
  await a.reload();
  await a.getByText("No active notifications.").waitFor();
  await a.getByText("Recycling collection").waitFor();
  await a.getByText("History",{exact:true}).click();
  await a.getByText("Recycling tomorrow").waitFor();
  console.log("PASS centre, unread count, desktop opt-in/out, cross-session dismissal and history");
} finally {
  await browser?.close();
  demo.kill();
}
