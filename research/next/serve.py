"""Local service of the laboratory: catalogue and engine runs. Read by the portal, server side.

python research/next/serve.py [port] [name]     (127.0.0.1 only, 8095 by default)

With a name, the service listens on every interface and answers to that host name too: only for a container whose
network the portal alone shares.

GET  /catalogue        pages and results, read from disk at each call
POST /run/<engine>     JSON in, result and receipt out, through host.py (own process, timeout, size limits)

No account, no data, no write. Only the reviewed bricks of this folder run. Two runs at a time.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore

import catalogue
import host

SLOTS = BoundedSemaphore(2)


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, status, value):
        raw = json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def local(self):
        """A web page reaching this port through a renamed host or a cross-site form is refused."""
        port = self.server.server_address[1]
        names = [f"{name}:{port}" for name in ("127.0.0.1", "localhost", self.server.name) if name]
        if self.headers.get("Host") in names and not self.headers.get("Origin"):
            return True
        self.reply(403, {"error": "local_callers_only"})
        return False

    def do_GET(self):
        if self.local():
            self.reply(
                *(
                    (200, catalogue.build())
                    if self.path == "/catalogue"
                    else (404, {"error": "not_found"})
                )
            )

    def do_POST(self):
        if not self.local():
            return
        size = self.headers.get("Content-Length", "")
        if not self.path.startswith("/run/") or not size.isdigit():
            self.reply(404, {"error": "not_found"})
        elif int(size) > host.MAX_BYTES:
            self.close_connection = True
            self.reply(413, {"error": "input_too_large"})
        elif not SLOTS.acquire(blocking=False):
            self.close_connection = True
            self.reply(429, {"error": "busy"})
        else:
            try:
                payload = json.loads(self.rfile.read(int(size)))
                if not isinstance(payload, dict):
                    raise host.Refused("object_expected")
                self.reply(200, host.run(self.path.removeprefix("/run/"), payload))
            except (host.Refused, ValueError, RecursionError) as error:
                self.reply(
                    422,
                    {"error": str(error) if isinstance(error, host.Refused) else "invalid_json"},
                )
            finally:
                SLOTS.release()

    def log_message(self, *_):
        pass


def server(port=8095, name=None):
    service = ThreadingHTTPServer(("0.0.0.0" if name else "127.0.0.1", port), Handler)
    service.name = name
    return service


if __name__ == "__main__":
    with server(int(sys.argv[1]) if sys.argv[1:] else 8095, *sys.argv[2:3]) as s:
        print(f"laboratory on http://{s.name or '127.0.0.1'}:{s.server_address[1]}", flush=True)
        s.serve_forever()
