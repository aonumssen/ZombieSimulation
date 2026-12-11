"""Exercise actual HTTP request parsing and handlers without needing an open port."""

import csv
from http.client import HTTPResponse
import io
import json
from types import SimpleNamespace
import unittest

from stage1 import Handler
from simulation import Simulation


class MemoryConnection:
    def __init__(self, data):
        self.data = data
        self.output = io.BytesIO()

    def makefile(self, *_):
        return io.BytesIO(self.data)

    def sendall(self, data):
        self.output.write(data)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(server_port=8765, simulation=Simulation())

    def request(self, path, data=None, origin=None):
        method = "POST" if data is not None else "GET"
        body = json.dumps(data).encode() if data is not None else b""
        headers = [f"{method} {path} HTTP/1.0", "Host: 127.0.0.1:8765",
                   "Content-Type: application/json", f"Content-Length: {len(body)}"]
        if origin:
            headers.append(f"Origin: {origin}")
        connection = MemoryConnection(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
        Handler(connection, ("127.0.0.1", 10000), self.server)
        response = HTTPResponse(MemoryConnection(connection.output.getvalue()))
        response.begin()
        payload = response.read()
        return response, payload

    def test_dashboard_and_static_assets(self):
        for path, mime in (("/", "text/html"), ("/style.css", "text/css"),
                           ("/app.js", "text/javascript")):
            response, payload = self.request(path)
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), mime)
            self.assertGreater(len(payload), 100)

    def test_step_reset_and_csv(self):
        response, payload = self.request("/api/step", {"count": 5})
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(payload)["tick"], 5)
        response, payload = self.request("/api/export.csv")
        rows = list(csv.DictReader(io.StringIO(payload.decode())))
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["tick"], "5")
        response, payload = self.request("/api/reset", {"seed": 7})
        self.assertEqual(json.loads(payload)["tick"], 0)

    def test_bad_settings_leave_run_unchanged(self):
        self.request("/api/step", {"count": 2})
        response, _ = self.request("/api/reset", {"humans": -5})
        self.assertEqual(response.status, 400)
        response, payload = self.request("/api/state")
        self.assertEqual(json.loads(payload)["tick"], 2)

    def test_cross_origin_mutation_rejected(self):
        response, _ = self.request("/api/step", {}, origin="https://example.org")
        self.assertEqual(response.status, 403)

    def test_invalid_step_count(self):
        for value in (0, -1, 101, True, "2"):
            with self.subTest(count=value):
                response, _ = self.request("/api/step", {"count": value})
                self.assertEqual(response.status, 400)

    def test_unknown_routes_return_404(self):
        self.assertEqual(self.request("/missing")[0].status, 404)
        self.assertEqual(self.request("/api/missing", {})[0].status, 404)

    def test_non_object_and_unknown_settings_rejected(self):
        for value in ([], {"unknown": 3}):
            self.assertEqual(self.request("/api/reset", value)[0].status, 400)


if __name__ == "__main__":
    unittest.main()
