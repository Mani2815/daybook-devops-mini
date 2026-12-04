import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import app
import database


class TaskBoardTest(unittest.TestCase):
    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_shared_board_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(database, "DB", str(Path(folder)/"tasks.db")):
            database.initialize()
            port = self.serve(database.Database)
            with patch.object(app, "STORE", f"http://127.0.0.1:{port}"):
                first, second = self.serve(app.Handler), self.serve(app.Handler)

                def request(port, path, status=200, form=None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
                    try:
                        conn.request("POST" if form else "GET", path, urlencode(form) if form else None)
                        response = conn.getresponse()
                        self.assertEqual(response.status, status)
                        return response.read().decode()
                    finally:
                        conn.close()

                key = str(uuid4())
                form = {"id": key, "title": "Review <release>"}
                request(first, "/tasks/create", 303, form)
                request(second, "/tasks/create", 303, form)
                self.assertIn("Review &lt;release&gt;", request(second, "/app"))
                for done in (True, False):
                    request(second, "/tasks/state", 303, {"id":key, "done":int(done)})
                    self.assertEqual(json.loads(request(first,"/api/tasks")), [dict(form, done=done)])
                request(first, "/tasks/create", 400, {"id":key,"title":"  "})
                request(first, "/readyz")
                self.assertIn('status="303"', request(second, "/metrics"))
