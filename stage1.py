#!/usr/bin/env python3
"""Start the Stage 1 observation dashboard. No third-party packages required."""

import argparse
import csv
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import threading
from urllib.parse import urlsplit
import webbrowser

from simulation import Config, Simulation

WEB = Path(__file__).resolve().parent / "web"
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8")}


def csv_data(simulation):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=["tick", "human", "infected", "zombie", "removed"],
                            lineterminator="\n")
    writer.writeheader()
    writer.writerows(simulation.history)
    return buffer.getvalue()


class Dashboard(HTTPServer):
    def __init__(self, address):
        self.simulation = Simulation()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, payload, content_type="application/json; charset=utf-8", code=200):
        data = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if content_type.startswith("text/csv"):
            self.send_header("Content-Disposition", 'attachment; filename="population.csv"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in STATIC:
            filename, content_type = STATIC[path]
            self.send((WEB / filename).read_bytes(), content_type)
        elif path == "/api/state":
            self.send(json.dumps(self.server.simulation.snapshot()))
        elif path == "/api/export.csv":
            self.send(csv_data(self.server.simulation), "text/csv; charset=utf-8")
        else:
            self.send(json.dumps({"error": "Not found."}), code=404)

    def do_POST(self):
        try:
            # Mutations are only accepted from this local dashboard or local scripts.
            origin = self.headers.get("Origin")
            expected = f"http://127.0.0.1:{self.server.server_port}"
            if origin and origin != expected:
                self.send(json.dumps({"error": "Use the local dashboard address."}), code=403)
                return
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Send application/json.")
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                raise ValueError("Request must contain 1 to 4096 bytes.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Request must be a JSON object.")
            path = urlsplit(self.path).path
            if path == "/api/reset":
                # Construct first so invalid settings do not destroy the current run.
                replacement = Simulation(Config(**data))
                self.server.simulation = replacement
            elif path == "/api/step":
                count = data.get("count", 1)
                if type(count) is not int or not 1 <= count <= 100:
                    raise ValueError("count must be an integer from 1 to 100.")
                for _ in range(count):
                    self.server.simulation.step()
            else:
                self.send(json.dumps({"error": "Not found."}), code=404)
                return
            self.send(json.dumps(self.server.simulation.snapshot()))
        except (ValueError, TypeError) as error:
            self.send(json.dumps({"error": str(error)}), code=400)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically")
    args = parser.parse_args()
    try:
        server = Dashboard(("127.0.0.1", args.port))
    except OSError as error:
        parser.exit(1, f"Could not start the dashboard: {error}\nTry python3 stage1.py --port 8766\n")
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Zombie Simulation is running at {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSimulation stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
