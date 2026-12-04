import json
import os
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

PAGE = Template(Path(__file__).with_name("board.html").read_text())
STORE = os.environ.get("TASK_STORE", "http://127.0.0.1:8081")


def store(path, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    req = Request(STORE + path, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=4) as response:
        return json.load(response)


def board(tasks):
    columns = {}
    for done, prefix, action in [(False, "open", "Complete"), (True, "done", "Reopen")]:
        rows = []
        for task in tasks:
            if task["done"] == done:
                rows.append(f'<li><span>{escape(task["title"])}</span><form action="/tasks/state" method="post">'
                            f'<input type="hidden" name="id" value="{task["id"]}">'
                            f'<input type="hidden" name="done" value="{int(not done)}"><button>{action}</button></form></li>')
        columns[prefix + "_count"] = len(rows)
        empty = "No completed tasks yet." if done else "No open tasks."
        columns[prefix + "_rows"] = "<ul>" + "".join(rows) + "</ul>" if rows else f'<p class="empty">{empty}</p>'
    return PAGE.substitute(key=uuid4(), **columns)


class Handler(BaseHTTPRequestHandler):
    counts = {}
    lock = Lock()

    def reply(self, code, body, mime="application/json", count=True):
        if count:
            with self.lock:
                self.counts[code] = self.counts.get(code, 0) + 1
        raw = body.encode()
        self.send_response(code)
        if code == 303:
            self.send_header("Location", "/app")
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            return self.reply(200, '{"status":"ok"}', count=False)
        if path == "/metrics":
            with self.lock:
                rows = [f'demo_requests_total{{status="{code}"}} {n}' for code,n in sorted(self.counts.items())]
            return self.reply(200, "# HELP demo_requests_total Application requests by status.\n# TYPE demo_requests_total counter\n" + "\n".join(rows) + "\n", "text/plain; version=0.0.4", False)
        if path == "/" and "text/html" not in self.headers.get("Accept", ""):
            return self.reply(200, json.dumps({"service":"devops-mini", "revision":os.getenv("REVISION","local")}))
        if path not in ("/", "/app", "/api/tasks", "/readyz"):
            return self.reply(404, '{"error":"Route not found"}')
        try:
            tasks = store("/tasks")
        except (OSError, URLError):
            return self.reply(503, '{"error":"Task storage unavailable"}', count=path != "/readyz")
        if path == "/readyz":
            return self.reply(200, '{"status":"ready"}', count=False)
        if path == "/api/tasks":
            return self.reply(200, json.dumps(tasks))
        self.reply(200, board(tasks), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path not in ("/tasks/create", "/tasks/state"):
            return self.reply(404, '{"error":"Route not found"}')
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError()
            fields = parse_qs(self.rfile.read(length).decode(), strict_parsing=True, max_num_fields=3)
            payload = {"id":fields["id"][0]}
            if self.path.endswith("create"):
                payload["title"] = fields["title"][0]
            else:
                payload["done"] = {"1":True, "0":False}[fields["done"][0]]
            store(self.path, payload)
        except (ValueError, KeyError):
            return self.reply(400, '{"error":"Invalid task form"}')
        except HTTPError as error:
            return self.reply(error.code, '{"error":"Task update failed"}')
        except OSError:
            return self.reply(503, '{"error":"Task storage unavailable"}')
        self.reply(303, "")


if __name__ == "__main__":
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
