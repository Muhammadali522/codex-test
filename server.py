import json
from random import SystemRandom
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

db.execute("""CREATE TABLE IF NOT EXISTS exams (
    id TEXT PRIMARY KEY, started REAL, status TEXT, position INTEGER,
    score INTEGER, questions TEXT)""")
rng = SystemRandom()


def variant():
    size, number, bits = rng.randint(12, 91), rng.randint(12, 91), rng.randint(4, 10)
    tasks = [
        (f"Сколько бит в {size} байтах?", size * 8, 8),
        (f"Какое десятичное число записано как {number:b}₂?", number, 1),
        (f"Сколько разных кодов длины {bits} бит существует?", 2**bits, 2**(bits-2))
    ]
    rng.shuffle(tasks)
    questions = []
    for title, correct, delta in tasks:
        options = [correct, correct + delta, correct - delta, correct + 2 * delta]
        rng.shuffle(options)
        questions.append([title, options, options.index(correct)])
    return questions


def record(attempt, event, now, index=None, answer=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM exams WHERE id=?", (attempt,)).fetchone()
        result = {}
        if event == "start":
            if row:
                return 409, {}
            tasks = variant()
            db.execute("INSERT INTO exams VALUES (?, ?, 'active', 0, 0, ?)",
                       (attempt, now, json.dumps(tasks)))
            result["question"] = tasks[0][:2]
        else:
            if not row or row[2] != "active":
                return 409, {}
            _, started, status, position, score, raw = row
            if now >= started + 180:
                status = event = "timeout"
            elif event == "answer":
                if type(index) is not int or index != position:
                    return 409, {}
                if type(answer) is not int or not 0 <= answer < 4:
                    return 400, {}
                tasks = json.loads(raw)
                score += int(answer == tasks[position][2])
                position += 1
                if position == len(tasks):
                    status = event = "submit"
                    result["score"] = score
                else:
                    result["question"] = tasks[position][:2]
            elif event in ("blur", "exit", "hidden", "leave", "timeout", "error"):
                status = event
            else:
                return 400, {}
            db.execute("UPDATE exams SET status=?, position=?, score=? WHERE id=?",
                       (status, position, score, attempt))
        db.execute("INSERT INTO events VALUES (?,?,?)", (attempt, event, now))
        return (410 if event == "timeout" else 200), result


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
            if not isinstance(event, str):
                return self.send_error(400)
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        code, result = record(attempt, event, time.time(), data.get("index"), data.get("answer"))
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

if __name__ == "__main__":
    print("http://127.0.0.1:8080")
    HTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
