"""Local-only, synthetic notification centre. No real credentials or sends."""

import json
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

from examples.calendar_bridge import Outbox, waste
from messenger.api import Handler
from messenger.store import Store

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Witchup Messenger · Local demo</title><link rel="stylesheet" href="/centre.css">
<aside class="witchup-centre" aria-label="Calendar">
<h2>Calendar · Simulation</h2>
<article><h3>Recycling collection</h3><time>COLLECTION_DAY</time>
<p>Evening reminder · 19:00 Europe/London</p>
<details><summary>Delivery trace</summary><p>Receipt <code>RECEIPT_ID</code></p>
<p>SIMULATED_ROUTES</p></details></article></aside>
<main></main><script type="module">
import {mountCentre} from "/centre.js";
const request = async (path, data) => {
  const result = await fetch("/v1/" + path, {
    method:data ? "POST":"GET",body:JSON.stringify(data),
    headers:{"Content-Type":"application/json","Authorization":"Bearer demo-alex"}
  });
  if (!result.ok) throw Error("API unavailable");
  return result.json();
};
window.centre=mountCentre(document.querySelector("main"),request);
</script></html>"""


class Demo(Handler):
    def do_GET(self):
        if self.path not in ("/", "/centre.css", "/centre.js"):
            return super().do_GET()
        if self.path == "/":
            content, mime = self.server.page.encode(), "text/html"
        else:
            content = Path("web" + self.path).read_bytes()
            mime = "text/css" if self.path.endswith(".css") else "text/javascript"
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    config = json.loads(Path("examples/lab.json").read_text())
    day = datetime.now(ZoneInfo("Europe/London")).date() + timedelta(days=1)
    due, body = waste(day, ["recycling"])
    store = Store(":memory:", config, due.timestamp)
    body["title"] = "Recycling tomorrow"
    box = Outbox(":memory:")
    box.schedule(due, body, "messenger")
    box.tick(due, lambda item: store.submit(config["credentials"]["demo-hub"], item))
    receipt = box.db.execute("SELECT receipt FROM jobs").fetchone()[0]
    box.db.close()
    for dest in config["routes"]:
        store.deliver(dest, lambda *_: "accepted")
    routes = store.db.execute(
        "SELECT destination,state FROM work WHERE id=? ORDER BY destination", (receipt,)
    )
    trace = " · ".join(f"{r[0]} {r[1]}" for r in routes)
    with ThreadingHTTPServer(("127.0.0.1", 0), Demo) as http:
        http.store = store
        http.page = (
            PAGE.replace("COLLECTION_DAY", day.strftime("%A %d %B %Y"))
            .replace("RECEIPT_ID", receipt)
            .replace("SIMULATED_ROUTES", trace)
        )
        print(f"http://127.0.0.1:{http.server_port}", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            store.db.close()
