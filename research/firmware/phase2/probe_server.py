#!/usr/bin/env python3
"""Phase 2 probe server: log every request, serve nothing.

The whole point is that this server CANNOT hand the camera a firmware image.
Every path returns 404, so even if the camera acts on the CGI and starts a
download, there is nothing to flash. The evidence we want is the request line
itself -- and the User-Agent, which tells us what the device fetches with.
"""
import datetime as dt
import http.server
import socketserver
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
LOG = "/tmp/phase2/requests.log"


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _log_request(self, method):
        peer = self.client_address[0]
        stamp = dt.datetime.now().isoformat(timespec="seconds")
        ua = self.headers.get("User-Agent", "(none)")
        rng = self.headers.get("Range", "")
        line = (f"{stamp}  {peer}  {method} {self.path}  UA={ua!r}"
                + (f"  Range={rng}" if rng else ""))
        print(line, flush=True)
        with open(LOG, "a") as fh:
            fh.write(line + "\n")
            for k, v in self.headers.items():
                fh.write(f"        {k}: {v}\n")

    def do_GET(self):
        self._log_request("GET")
        body = b"phase2 probe: nothing is served here\n"
        self.send_response(404)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self._log_request("HEAD")
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        self._log_request("POST")
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    print(f"phase2 probe server on 0.0.0.0:{PORT} -- serves 404 for everything",
          flush=True)
    with Server(("0.0.0.0", PORT), Handler) as httpd:
        httpd.serve_forever()
