"""The local web server: the page, four lines from a recording, and speech for a line."""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import config, lines
from .sarvam import SarvamError, UnusableReply, media_type

log = logging.getLogger("sayafterme")

HOST = "127.0.0.1"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "media-src blob:; img-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class Refused(Exception):
    """A request we will not serve, with a sentence for the person."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def write_lines(client, audio: bytes, content_type: str, wanted_language: str) -> dict:
    """Recording in, four lines out."""
    transcript, spoken = client.transcribe(audio, content_type)
    if not transcript:
        raise Refused(
            422,
            "I did not catch any words. Move closer to the microphone and try again.",
        )
    language = wanted_language
    if language == config.AUTO_LANGUAGE:
        language = spoken if spoken in config.LANGUAGES else config.FALLBACK_LANGUAGE
    messages = lines.build_messages(transcript, config.LANGUAGES[language][0])
    for attempt in (1, 2):
        try:
            found = lines.parse_lines(client.chat(messages, strict=attempt == 2))
        except (ValueError, UnusableReply) as error:
            # %r: text from outside must not be able to write terminal escapes.
            why = getattr(error, "detail", "") or str(error)
            log.info("unusable reply on attempt %s: %r", attempt, why)
            continue
        return {
            "transcript": transcript,
            "spoken_language": spoken,
            "language": language,
            "lines": found,
        }
    raise Refused(502, "Could not write your lines. Try again.")


class Handler(BaseHTTPRequestHandler):
    server_version = "SayAfterMe"
    sys_version = ""
    timeout = 30

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def log_message(self, format, *args):
        if not self.server.quiet:
            super().log_message(format, *args)

    def _answer(self, handle):
        try:
            handle()
        except Refused as refused:
            self._send_json(refused.status, {"error": refused.message})
        except SarvamError as error:
            # %r: reply text from outside must not be able to write terminal escapes.
            log.error("Sarvam failed: %r", error.detail or error.message)
            self._send_json(502, {"error": error.message})
        except ConnectionError:
            log.info("the browser closed the connection")
        except Exception:
            log.exception("request failed")
            self._send_json(500, {"error": "Something went wrong here. Try again."})

    def _check_host(self):
        # Stops another site reaching this server through a name that points at 127.0.0.1.
        if self.headers.get("Host") not in self.server.allowed_hosts:
            raise Refused(403, "Open this page at its 127.0.0.1 address.")

    def _get(self):
        self._check_host()
        path = urlsplit(self.path).path
        if path == "/favicon.ico":
            self._send(204, "image/x-icon", b"")
            return
        if path not in STATIC:
            raise Refused(404, "Not found.")
        name, kind = STATIC[path]
        self._send(200, kind, (config.WEB_DIR / name).read_bytes())

    def _post(self):
        url = urlsplit(self.path)
        routes = {
            "/api/lines": (self._lines, config.MAX_AUDIO_BYTES),
            "/api/speak": (self._speak, config.MAX_JSON_BYTES),
        }
        route, limit = routes.get(url.path, (None, config.MAX_JSON_BYTES))
        # Read first: refusing with bytes still unread can reset the connection.
        body = self._read_body(limit)
        self._check_host()
        # Browsers send Origin on every POST, so another page cannot spend our credits.
        if self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            raise Refused(403, "This request did not come from the app's own page.")
        if route is None:
            raise Refused(404, "Not found.")
        route(body, parse_qs(url.query))

    def _read_body(self, limit: int) -> bytes:
        declared = self.headers.get("Content-Length", "")
        if not (declared.isascii() and declared.isdigit()):
            raise Refused(411, "The request did not say how long it is.")
        if int(declared) > limit:
            raise Refused(413, "That is too large.")
        return self.rfile.read(int(declared))

    def _lines(self, body: bytes, query: dict):
        kind = media_type(self.headers.get("Content-Type", ""))
        if kind not in config.AUDIO_TYPES:
            raise Refused(415, "That is not a recording this app can read.")
        if not body:
            raise Refused(400, "The recording was empty. Try again.")
        language = query.get("language", [config.AUTO_LANGUAGE])[0]
        if language != config.AUTO_LANGUAGE and language not in config.LANGUAGES:
            raise Refused(400, "That language is not supported.")
        self._send_json(200, write_lines(self.server.client, body, kind, language))

    def _speak(self, body: bytes, query: dict):
        if media_type(self.headers.get("Content-Type", "")) != "application/json":
            raise Refused(415, "Send JSON.")
        try:
            data = json.loads(body)
            text, language = data["text"], data["language"]
        except (ValueError, KeyError, TypeError) as error:
            raise Refused(400, "Send a text and a language.") from error
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > config.MAX_SPEAK_CHARS
        ):
            raise Refused(400, "The line is empty or too long.")
        if not isinstance(language, str) or language not in config.LANGUAGES:
            raise Refused(400, "That language is not supported.")
        self._send(200, "audio/mpeg", self.server.client.speak(text, language))

    def _send_json(self, status: int, data: dict):
        body = json.dumps(data, ensure_ascii=False).encode()
        self._send(status, "application/json; charset=utf-8", body)

    def _send(self, status: int, kind: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def create_server(
    client, port: int = config.PORT, quiet: bool = False
) -> ThreadingHTTPServer:
    """A server bound to this computer only."""
    server = ThreadingHTTPServer((HOST, port), Handler)
    bound = server.server_address[1]
    server.client = client
    server.quiet = quiet
    # Not "localhost": another program could answer to that name on the IPv6 side.
    server.allowed_hosts = {f"127.0.0.1:{bound}"}
    return server
