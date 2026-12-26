"""Optional, authenticated loopback UI. No generic file server or target URL API."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
from urllib.parse import parse_qs, urlsplit

from .control import Conflict, TOKEN
from .offline_voice import OfflineVoice, VoiceUnavailable
from .protocol import decode

WEB = Path(__file__).parent / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/field.js": ("field.js", "text/javascript"),
    "/inspector.js": ("inspector.js", "text/javascript"),
    "/voice.js": ("voice.js", "text/javascript"),
    "/capture.js": ("capture.js", "text/javascript"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}


class LocalServer(ThreadingHTTPServer):
    def __init__(self, runtime, port=0):
        self.runtime = runtime
        self.speech = OfflineVoice()
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    @property
    def entry(self):
        return self.origin + "/#" + self.token

    def server_close(self):
        super().server_close()
        self.speech.close()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *args):
        # Request paths, capabilities and utterances never enter the access log.
        pass

    def reply(self, status, body, mime="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                             "base-uri 'none'; object-src 'none'; form-action 'none'; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            self.close_connection = True

    def _view(self):
        view = self.headers.get("X-OpenDex-View", "")
        supplied = self.headers.get("Authorization", "")
        if (self.headers.get_all("Host") != [self.server.host] or
                self.headers.get_all("X-OpenDex-View") != [view] or
                self.headers.get_all("Authorization") != [supplied] or
                not TOKEN.fullmatch(view) or not supplied.isascii() or
                not secrets.compare_digest(supplied, "Bearer " + self.server.token)):
            raise PermissionError
        return view

    def do_GET(self):
        try:
            if self.headers.get_all("Host") != [self.server.host]:
                raise PermissionError
            url = urlsplit(self.path)
            if url.path == "/api/state":
                view = self._view()
                after = int(parse_qs(url.query, max_num_fields=2).get("after", [-1])[0])
                return self.reply(200, self.server.runtime.snapshot(after, view=view, picture=True))
            if url.path == "/api/trace":
                self._view()
                query = parse_qs(url.query, strict_parsing=True, max_num_fields=1)
                if set(query) != {"id"} or not query["id"][0].isdecimal():
                    raise ValueError
                trace = self.server.runtime.trace(int(query["id"][0]))
                if trace is None:
                    return self.reply(404, {"error": "TRACE_EXPIRED"})
                return self.reply(200, trace)
            if url.path in ASSETS:
                name, mime = ASSETS[url.path]
                return self.reply(200, (WEB / name).read_bytes(), mime)
            return self.reply(404, {"error": "NOT_FOUND"})
        except PermissionError:
            return self.reply(403, {"error": "ACCESS_DENIED"})
        except (ValueError, OSError):
            return self.reply(400, {"error": "BAD_REQUEST"})

    def do_POST(self):
        # Consume a bounded body before rejecting it. Never parse unauthorized content.
        try:
            self.close_connection = True
            if (self.headers.get_all("Transfer-Encoding") or
                    len(self.headers.get_all("Content-Length", [])) != 1 or
                    len(self.headers.get_all("Content-Type", [])) != 1):
                raise ValueError
            size = int(self.headers["Content-Length"])
            audio = self.path == "/api/voice/hear"
            if not 0 < size <= (224000 if audio else 4096):
                return self.reply(413, {"error": "INVALID_SIZE"})
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError
            view = self._view()
            if self.headers.get_all("Origin") != [self.server.origin]:
                raise PermissionError
            runtime = self.server.runtime
            mime = self.headers.get_content_type()
            if audio:
                if mime != "application/octet-stream" or size % 2 or size < 3200:
                    raise ValueError
                if runtime.snapshot(view=view)["mic"] != "mine":
                    raise PermissionError
                text, score = self.server.speech.hear(raw)
                return self.reply(200, {"text": text, "confidence": score})
            if mime != "application/json":
                raise ValueError
            data = decode(raw)
            if self.path == "/api/voice/init" and data == {}:
                return self.reply(200, {"engine": self.server.speech.warmup()})
            if self.path != "/api/control":
                return self.reply(404, {"error": "NOT_FOUND"})
            return self.reply(200, runtime.request(view, data))
        except PermissionError:
            return self.reply(403, {"error": "ACCESS_DENIED"})
        except VoiceUnavailable:
            return self.reply(503, {"error": "VOICE_UNAVAILABLE"})
        except Conflict as exc:
            return self.reply(409, {"error": str(exc)})
        except (TypeError, ValueError, RecursionError, OverflowError, OSError):
            return self.reply(400, {"error": "BAD_REQUEST"})
