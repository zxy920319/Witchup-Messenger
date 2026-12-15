"""Local-only, synthetic notification centre. No real credentials or sends."""

import json
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

from examples.calendar_bridge import utc
from messenger.api import Handler
from messenger.store import Store

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Witchup Messenger · Local demo</title><link rel="stylesheet" href="/centre.css">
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
            content, mime = PAGE.encode(), "text/html"
        else:
            content = Path("web" + self.path).read_bytes()
            mime = "text/css" if self.path.endswith(".css") else "text/javascript"
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    config = json.loads(Path("examples/lab.json").read_text())
    store = Store(":memory:", config)
    store.submit(
        config["credentials"]["demo-hub"],
        {
            "version": 1,
            "source": "witchup-hub",
            "type": "waste-watch.collection.reminder",
            "audience": "household",
            "key": "calendar/demo/tomorrow/evening",
            "priority": "normal",
            "revision": 1,
            "title": "Recycling tomorrow",
            "message": "Put out the green bin tonight.",
            "expires_at": utc(datetime.now(UTC) + timedelta(hours=1)),
            "actions": [],
        },
    )
    with ThreadingHTTPServer(("127.0.0.1", 0), Demo) as http:
        http.store = store
        print(f"http://127.0.0.1:{http.server_port}", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            store.db.close()
