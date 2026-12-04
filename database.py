"""Single-writer SQLite service used by both web replicas."""
import json
import os
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DB = os.environ.get("TASK_DB", "/data/tasks.sqlite3")


def initialize():
    with closing(sqlite3.connect(DB)) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)")


class Database(BaseHTTPRequestHandler):
    def reply(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/tasks":
            return self.reply(404, {})
        with closing(sqlite3.connect(DB)) as conn:
            tasks = [{"id": k, "title": t, "done": bool(d)}
                     for k, t, d in conn.execute("SELECT id,title,done FROM tasks ORDER BY rowid DESC")]
        self.reply(200, tasks)

    def do_POST(self):
        if self.path not in ("/tasks/create", "/tasks/state"):
            return self.reply(404, {})
        try:
            from uuid import UUID
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            key = str(UUID(data["id"]))
            with closing(sqlite3.connect(DB)) as conn, conn:
                if self.path.endswith("create"):
                    title = data["title"].strip()
                    if not 1 <= len(title) <= 120:
                        raise ValueError()
                    conn.execute("INSERT INTO tasks(id,title) VALUES (?,?) ON CONFLICT(id) DO NOTHING", (key, title))
                else:
                    if type(data["done"]) is not bool:
                        raise ValueError()
                    changed = conn.execute("UPDATE tasks SET done=? WHERE id=?", (data["done"], key))
                    if changed.rowcount == 0:
                        return self.reply(404, {"error": "Task missing"})
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.reply(400, {"error": "Invalid task"})
        self.reply(200, {"id": key})


if __name__ == "__main__":
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    initialize()
    ThreadingHTTPServer(("", 8081), Database).serve_forever()
