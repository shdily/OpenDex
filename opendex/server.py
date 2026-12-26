"""Loopback-only HTTP control plane for the two built-in scenarios."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .runtime import Conflict
from .dialogue import reply
from .speech import Speech, SpeechUnavailable

WEB = Path(__file__).parent / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/voice.js": ("voice.js", "text/javascript"),
    "/capture.js": ("capture.js", "text/javascript"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}


class LocalServer(ThreadingHTTPServer):
    def __init__(self, runtime, port=0):
        self.runtime = runtime
        self.speech = Speech()
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    def server_close(self):
        super().server_close()
        self.speech.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if args and str(args[0]).startswith("GET /api/state"):
            return
        super().log_message(fmt, *args)

    def reply(self, status, body, mime="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                         "base-uri 'none'; object-src 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.reply(403, {"error": "Host rejected"})
        url = urlsplit(self.path)
        if url.path == "/api/state":
            try:
                after = int(parse_qs(url.query).get("after", [-1])[0])
            except ValueError:
                return self.reply(400, {"error": "Invalid frame"})
            return self.reply(200, self.server.runtime.snapshot(after))
        if url.path in ASSETS:
            name, mime = ASSETS[url.path]
            return self.reply(200, (WEB / name).read_bytes(), mime)
        self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if (self.headers.get("Host") != self.server.host or
                self.headers.get("Origin") != self.server.origin):
            return self.reply(403, {"error": "Origin rejected"})
        if self.path not in {"/api/control", "/api/dialogue", "/api/voice/init",
                             "/api/voice/hear", "/api/voice/speak"}:
            return self.reply(404, {"error": "Not found"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path == "/api/voice/hear":
                if (self.headers.get_content_type() != "application/octet-stream" or
                        size % 2 or not 3200 <= size <= 224000):
                    raise ValueError
                text = self.server.speech.transcribe(self.rfile.read(size))
                return self.reply(200, {"text": text})
            if not 0 < size <= 1024 or self.headers.get_content_type() != "application/json":
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if self.path == "/api/voice/init" and body == {}:
                return self.reply(200, self.server.speech.call("init"))
            if self.path == "/api/voice/speak":
                if (not isinstance(body, dict) or not isinstance(body.get("text"), str)
                        or not 1 <= len(body["text"]) <= 160):
                    raise ValueError
                return self.reply(200, self.server.speech.call("speak", text=body["text"]))
            if self.path == "/api/dialogue":
                if (not isinstance(body, dict) or set(body) != {"text", "epoch"} or
                        not isinstance(body["text"], str) or len(body["text"]) > 120
                        or type(body["epoch"]) is not int):
                    raise ValueError
                return self.reply(200, reply(self.server.runtime, body["text"], body["epoch"]))
            if self.path != "/api/control":
                raise ValueError
            if not isinstance(body, dict) or set(body) != {"action", "epoch"}:
                raise ValueError
            if body["action"] not in ("start", "pause", "resume", "stop", "desk", "touch"):
                raise ValueError
            self.server.runtime.command(body["action"], body["epoch"])
        except SpeechUnavailable as exc:
            return self.reply(503, {"error": str(exc)})
        except (ValueError, TypeError):
            return self.reply(400, {"error": "Invalid command"})
        except Conflict as exc:
            return self.reply(409, {"error": str(exc)})
        self.reply(200, {"ok": True})
