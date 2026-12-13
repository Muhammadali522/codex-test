import json
import sqlite3
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

page = Path(__file__).with_name("docs").joinpath("index.html").read_text(encoding="utf8")
page = page.replace("const api = '';", "const api = '/events';").encode()
db = sqlite3.connect(Path.home() / "contour-demo.sqlite3")
db.execute("CREATE TABLE IF NOT EXISTS events (attempt TEXT, event TEXT, stamp REAL)")
db.execute("CREATE INDEX IF NOT EXISTS by_attempt ON events(attempt)")

def record(attempt, event, now):
    with db:
        expired = False
        rows = db.execute("SELECT event, stamp FROM events WHERE attempt=? ORDER BY rowid", (attempt,)).fetchall()
        if not rows:
            if event != "start":
                return 409
        elif rows[-1][0] not in ("start", "next") or event == "start":
            return 409
        elif now >= rows[0][1] + 180:
            event = "timeout"
            expired = True
        db.execute("INSERT INTO events VALUES (?,?,?)", (attempt, event, now))
        return 410 if expired else 204

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page)

    def do_POST(self):
        if self.path != "/events":
            return self.send_error(404)
        if self.headers.get("Origin") != "http://127.0.0.1:8080":
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 512:
                return self.send_error(413)
            data = json.loads(self.rfile.read(size))
            attempt = str(uuid.UUID(str(data["attempt"])))
            event = data["event"]
            if event not in ("start","next","exit","hidden","blur","leave","submit","timeout"):
                return self.send_error(400)
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        self.send_response(record(attempt, event, time.time()))
        self.end_headers()

if __name__ == "__main__":
    print("http://127.0.0.1:8080")
    HTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
