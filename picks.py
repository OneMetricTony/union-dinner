"""Tiny shared Top-3 store for the Union dinner page. Stdlib only. No auth by design (anyone with the link may edit)."""
import json, os, threading, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "picks.json")
LOCK = threading.Lock()
ALLOWED = {"https://onemetrictony.github.io"}


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        return {"picks": list(d.get("picks", []))[:3], "updated": d.get("updated"), "version": int(d.get("version", 0))}
    except Exception:
        return {"picks": [], "updated": None, "version": 0}


STATE = load()


def save(picks):
    STATE["picks"] = picks
    STATE["version"] += 1
    STATE["updated"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(STATE, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, FILE)


class H(BaseHTTPRequestHandler):
    server_version = "picks/1"

    def log_message(self, *a):
        pass

    def cors(self):
        o = self.headers.get("Origin", "")
        self.send_header("Access-Control-Allow-Origin", o if o in ALLOWED else "*")
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")

    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if self.path.split("?")[0] not in ("/picks", "/picks/"):
            return self.reply(404, {"error": "not found"})
        with LOCK:
            self.reply(200, dict(STATE))

    def do_POST(self):
        if self.path.split("?")[0] not in ("/picks", "/picks/"):
            return self.reply(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if n < 0 or n > 4096:
            return self.reply(413, {"error": "body must be at most 4 KB"})
        try:
            picks = json.loads(self.rfile.read(n).decode("utf-8")).get("picks")
        except Exception:
            return self.reply(400, {"error": "bad JSON"})
        if (not isinstance(picks, list) or len(picks) > 3
                or not all(isinstance(p, str) and 0 < len(p) <= 120 for p in picks)):
            return self.reply(400, {"error": "picks must be a list of at most 3 strings, each 1-120 chars"})
        with LOCK:
            save(picks)
            self.reply(200, dict(STATE))


if __name__ == "__main__":
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("127.0.0.1", 8471), H).serve_forever()
