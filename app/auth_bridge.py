"""Local-browser OAuth handoff. Tokens are never written to HTTP logs or URLs."""
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CLIENT_ID = "kd1unb4b3q4t58fwlpcbzcbnm76a8fp"
ORIGIN = os.environ.get("PUBLIC_ORIGIN", "https://lemanczyk-it.pl")
ASSETS = Path(__file__).parent / "web"


def parse_callback(callback, expected_state):
    if not isinstance(callback, str) or len(callback) > 8192:
        raise ValueError("Niepoprawny adres powrotny.")
    url = urllib.parse.urlsplit(callback)
    if (url.scheme != "https" or url.netloc != "www.twitch.tv" or url.path != "/"
            or url.query or url.username or url.password):
        raise ValueError("Wklej pełny adres https://www.twitch.tv/#access_token=…")
    data = urllib.parse.parse_qs(url.fragment, keep_blank_values=True)
    if any(len(values) != 1 for values in data.values()):
        raise ValueError("Adres zawiera powtórzone parametry.")
    if "error" in data:
        raise ValueError("Twitch nie zatwierdził dostępu. Rozpocznij ponownie.")
    state = data.get("state", [""])[0]
    if not expected_state or not hmac.compare_digest(state.encode(), expected_state.encode()):
        raise ValueError("Adres pochodzi z innej próby logowania. Użyj przycisku na tej stronie.")
    token = data.get("access_token", [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9]{20,128}", token):
        raise ValueError("Brak poprawnego tokenu w adresie powrotnym.")
    return token


def validate_token(token):
    request = urllib.request.Request(
        "https://id.twitch.tv/oauth2/validate",
        headers={"Authorization": f"OAuth {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
    except urllib.error.HTTPError:
        raise ValueError("Twitch odrzucił sesję. Zaloguj się ponownie.") from None
    except (OSError, ValueError):
        raise ValueError("Nie udało się potwierdzić sesji z Twitch. Spróbuj ponownie.") from None
    if data.get("client_id") != CLIENT_ID or not data.get("user_id"):
        raise ValueError("Ta sesja nie została wydana dla logowania minera.")
    return data


class LoginBridge:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = ""
        self.pending = None
        self.status = "starting"
        self.user_id = None
        self.runtime = {"ready": False, "phase": "starting", "checked": 0}

    def begin(self):
        with self.lock:
            self.state = secrets.token_urlsafe(32)
            self.pending = None
            self.status = "awaiting_login"
            self.user_id = None

    def snapshot(self):
        with self.lock:
            query = urllib.parse.urlencode({
                "client_id": CLIENT_ID, "redirect_uri": "https://www.twitch.tv/",
                "response_type": "token", "scope": "", "state": self.state,
            })
            return {"status": self.status, "user_id": self.user_id,
                    "authorize_url": "https://id.twitch.tv/oauth2/authorize?" + query
                    if self.status == "awaiting_login" else None}

    def submit(self, callback):
        with self.lock:
            if self.status != "awaiting_login":
                raise ValueError("Aplikacja nie oczekuje teraz na logowanie.")
            state = self.state
        token = parse_callback(callback, state)
        validate_token(token)
        with self.lock:
            if self.status != "awaiting_login" or self.state != state:
                raise ValueError("Próba logowania już się zmieniła. Odśwież stronę.")
            self.pending = token
            self.state = ""
            self.status = "verifying"

    def take_token(self):
        with self.lock:
            token, self.pending = self.pending, None
            return token

    def authenticated(self, user_id):
        with self.lock:
            self.status = "authenticated"
            self.user_id = str(user_id)
            self.state = ""


def start_server(bridge, host="0.0.0.0", port=5801):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def respond(self, status, body, content_type="application/json; charset=utf-8"):
            if isinstance(body, dict):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/state":
                return self.respond(200, bridge.snapshot())
            if self.path == "/health":
                runtime = bridge.runtime
                healthy = (runtime.get("ready", False)
                           and time.time() - runtime.get("checked", 0) < 75
                           and runtime.get("phase") not in ("stalled", "error"))
                return self.respond(200 if healthy else 503, {"ok": healthy})
            if self.path == "/api/runtime":
                return self.respond(200, bridge.runtime)
            files = {"/": ("index.html", "text/html; charset=utf-8"),
                     "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                     "/style.css": ("style.css", "text/css; charset=utf-8")}
            if self.path not in files:
                return self.respond(404, {"error": "Nie znaleziono."})
            name, content_type = files[self.path]
            return self.respond(200, (ASSETS / name).read_bytes(), content_type)

        def do_POST(self):
            if self.path != "/api/login":
                return self.respond(404, {"error": "Nie znaleziono."})
            if (self.headers.get("Origin") != ORIGIN
                    or self.headers.get("X-WoT-Request") != "1"
                    or self.headers.get_content_type() != "application/json"):
                return self.respond(403, {"error": "Odśwież stronę logowania."})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size <= 0 or size > 10000:
                    return self.respond(413, {"error": "Niepoprawna długość danych."})
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("Niepoprawne dane formularza.")
                bridge.submit(body.get("callback"))
            except (ValueError, UnicodeError):
                return self.respond(400, {"error": "Niepoprawny adres lub sesja. Otwórz Twitch przyciskiem, zatwierdź dostęp i skopiuj pełny adres powrotny ponownie."})
            return self.respond(200, {"ok": True})

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
