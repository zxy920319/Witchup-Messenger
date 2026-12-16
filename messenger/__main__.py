import argparse
import json
import signal
import threading
from pathlib import Path

from .api import server
from .delivery import worker
from .store import Store


def main():
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("--db", default="messenger.sqlite")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    store = Store(args.db, config)
    stop = threading.Event()

    def maintain():
        while not stop.is_set():
            store.prune()
            stop.wait(60)

    def push_worker():
        from .push import flush

        while not stop.is_set():
            if not config.get("paused"):
                flush(store)
            stop.wait(10)

    with server(store, (args.bind, args.port)) as http:
        threads = [
            threading.Thread(target=worker, args=(store, d, stop))
            for d in config["routes"]
            if not config.get("paused")
        ]
        threads.append(threading.Thread(target=maintain))
        threads.append(threading.Thread(target=push_worker))
        if "mqtt" in config and not config.get("paused"):
            from .mqtt import publish_loop

            threads.append(threading.Thread(target=publish_loop, args=(store, stop)))
        for t in threads:
            t.start()
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            for t in threads:
                t.join()
            store.db.close()


if __name__ == "__main__":
    main()
