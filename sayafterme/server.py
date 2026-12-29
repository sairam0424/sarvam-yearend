"""The web server: the page and its sample, four lines from a recording, speech for a
line, the check of a line said back, a line in English letters or with its meaning, and a
caption with hashtags for the reel.

On a person's own computer it listens to that computer only. A public copy (see
sayafterme/guard.py) listens for the host's proxy and puts limits on every call.
"""

import contextlib
import functools
import json
import logging
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import config, guard, heard, lines, postkit, rewrite
from .guard import Refused
from .examples import EXAMPLES, MEANINGS_IN
from .sarvam import SarvamError, UnusableReply, media_type

log = logging.getLogger("sayafterme")

HOST = "127.0.0.1"
# Shrikhand for Latin headlines and Anek for everything else, under the SIL Open Font License
# (web/fonts/OFL.txt). One file per script, so a visitor downloads only what their lines need.
# A changed file needs a new name, because the browser keeps a font for a year.
FONTS = (
    "shrikhand-latin-400",
    "anek-latin-var",
    "anek-devanagari-var",
    "anek-bengali-var",
    "anek-tamil-var",
    "anek-telugu-var",
    "anek-gujarati-var",
    "anek-kannada-var",
    "anek-malayalam-var",
    "anek-gurmukhi-var",
    "anek-odia-var",
)
SCRIPTS = ("app.js", "check.js", "extras.js", "studio.js")
SHEETS = ("style.css", "home.css", "studio.css")
# "Watch a sample" (web/sample): four lines in each of these, with their audio.
SAMPLE_LANGUAGES = ("hi", "en", "ta", "bn")
SAMPLE_AUDIO = tuple(
    f"sample/{language}-{number}.mp3"
    for language in SAMPLE_LANGUAGES
    for number in range(1, lines.LINE_COUNT + 1)
)
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    **{f"/{name}": (name, "text/javascript; charset=utf-8") for name in SCRIPTS},
    **{f"/{name}": (name, "text/css; charset=utf-8") for name in SHEETS},
    "/fonts/OFL.txt": ("fonts/OFL.txt", "text/plain; charset=utf-8"),
    **{
        f"/fonts/{face}-v6.woff2": (f"fonts/{face}-v6.woff2", "font/woff2")
        for face in FONTS
    },
    "/sample/sample.json": ("sample/sample.json", "application/json; charset=utf-8"),
    **{f"/{name}": (name, "audio/mpeg") for name in SAMPLE_AUDIO},
}
KEPT_BY_THE_BROWSER = "public, max-age=31536000, immutable"
API_PATHS = (
    "/api/lines",
    "/api/speak",
    "/api/heard",
    "/api/reading",
    "/api/example",
    "/api/rewrite",
    "/api/postkit",
)
METHODS = ("GET", "HEAD", "POST")
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "font-src 'self'; media-src blob:; img-src 'self'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    # Browsers read this over https only, so a local copy is unaffected.
    "Strict-Transport-Security": "max-age=31536000",
}


def write_lines(
    client,
    audio: bytes,
    content_type: str,
    wanted_language: str,
    show_detail: bool = True,
    tone: str = "",
) -> dict:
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
    messages = lines.build_messages(transcript, config.LANGUAGES[language][0], tone)
    for attempt in (1, 2):
        try:
            written = lines.parse_lines(client.chat(messages, strict=attempt == 2))
        except (ValueError, UnusableReply) as error:
            # %r: text from outside must not be able to write terminal escapes.
            why = getattr(error, "detail", "") or str(error)
            log.info(
                "unusable reply on attempt %s: %r",
                attempt,
                why if show_detail else "",
            )
            continue
        return {
            "transcript": transcript,
            "spoken_language": spoken,
            "language": language,
            "lines": lines.apply_tone(written, tone, language),
        }
    raise Refused(502, "Could not write your lines. Try again.")


def rewrite_line(
    client, line: str, language: str, style: str, show_detail: bool = True
) -> str:
    """One line in, the same line said another way out. Asked once: the person can press
    again, and a second ask would take more of Sarvam's chat limit than was counted."""
    messages = rewrite.build_messages(line, config.LANGUAGES[language][0], style)
    try:
        reply = client.chat(messages, max_tokens=rewrite.MAX_TOKENS)
        return rewrite.parse(reply, line, language)
    except (ValueError, AttributeError, UnusableReply) as error:
        # %r: text from outside must not be able to write terminal escapes.
        why = getattr(error, "detail", "") or str(error)
        log.info("unusable rewrite: %r", why if show_detail else "")
        raise Refused(502, "Could not change that line. Try again.") from error


def write_post_kit(client, said: list, language: str, show_detail: bool = True) -> dict:
    """Four lines in, a caption and hashtags out. Asked once, as a rewrite is."""
    messages = postkit.build_messages(said, config.LANGUAGES[language][0])
    try:
        reply = client.chat(messages, max_tokens=postkit.MAX_TOKENS)
        return postkit.parse(reply, said, language)
    except (ValueError, UnusableReply) as error:
        # %r: text from outside must not be able to write terminal escapes.
        why = getattr(error, "detail", "") or str(error)
        log.info("unusable post kit: %r", why if show_detail else "")
        raise Refused(502, "Could not write your caption. Try again.") from error


def _is_a_line(text, most: int = config.MAX_LINE_CHARS) -> bool:
    return isinstance(text, str) and bool(text.strip()) and len(text) <= most


class Handler(BaseHTTPRequestHandler):
    server_version = "SayAfterMe"
    sys_version = ""
    timeout = 30
    _note = ""  # what the public log adds about a call: a fingerprint and its cost

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def do_HEAD(self):
        self._answer(self._get)  # _send leaves the body off

    def log_request(self, code="-", size="-"):
        if self.server.site is None:
            super().log_request(code, size)
        elif not self.server.quiet:
            # The public copy logs no address, no query and no words. Method and path
            # are the caller's own text, so only the ones we know are written down.
            # split, not urlsplit: urlsplit raises on a broken address.
            path = getattr(self, "path", "").split("?", 1)[0]
            if path not in STATIC and path not in API_PATHS:
                path = "(other)"
            method = self.command if self.command in METHODS else "(other)"
            status = getattr(code, "value", code)
            log.info("%s %s %s%s", method, path, status, self._note)

    def log_message(self, format, *args):
        # The built-in lines carry addresses and raw request lines.
        if not self.server.quiet and self.server.site is None:
            super().log_message(format, *args)

    def _answer(self, handle):
        public = self.server.site is not None
        try:
            handle()
        except Refused as refused:
            hint = {"final": True} if refused.message in guard.FINAL else {}
            self._send_json(refused.status, {"error": refused.message, **hint})
        except SarvamError as error:
            # %r: reply text from outside must not be able to write terminal escapes.
            # It can also repeat what someone said, so a public copy leaves it out and
            # logs only which call failed and how.
            if public:
                log.error("Sarvam failed: %r %s", error.message, error.where)
            else:
                log.error("Sarvam failed: %r", error.detail or error.message)
            self._send_json(502, {"error": error.message})
        except ConnectionError:
            log.info("the browser closed the connection")
        except Exception as error:
            if public:
                # A crash message can hold someone's words: log only where it happened.
                where = "".join(traceback.format_tb(error.__traceback__))
                log.error("request failed: %s\n%s", type(error).__name__, where)
            else:
                log.exception("request failed")
            self._send_json(500, {"error": "Something went wrong here. Try again."})

    def _check_host(self):
        # Stops another site reaching this server through a name that points at it.
        if self.headers.get("Host") not in self.server.allowed_hosts:
            where = "own" if self.server.site else "127.0.0.1"
            raise Refused(403, f"Open this page at its {where} address.")

    def _get(self):
        self._check_host()
        path = urlsplit(self.path).path
        if path == "/favicon.ico":
            self._send(204, "image/x-icon", b"")
            return
        if path not in STATIC:
            raise Refused(404, "Not found.")
        name, kind = STATIC[path]
        kept = KEPT_BY_THE_BROWSER if kind == "font/woff2" else None
        self._send(200, kind, (config.WEB_DIR / name).read_bytes(), kept)

    def _post(self):
        url = urlsplit(self.path)
        routes = {
            "/api/lines": (self._lines, config.MAX_AUDIO_BYTES),
            "/api/speak": (self._speak, config.MAX_JSON_BYTES),
            "/api/heard": (self._heard, config.MAX_HEARD_BYTES),
            "/api/reading": (self._reading, config.MAX_JSON_BYTES),
            "/api/example": (self._example, config.MAX_JSON_BYTES),
            "/api/rewrite": (self._rewrite, config.MAX_JSON_BYTES),
            "/api/postkit": (self._postkit, config.MAX_POSTKIT_BYTES),
        }
        route, limit = routes.get(url.path, (None, config.MAX_JSON_BYTES))
        # Read first: refusing with bytes still unread can reset the connection.
        body = self._read_body(limit)
        self._check_host()
        # Browsers send Origin on every POST, so another page cannot spend our credits.
        # A script can forge it, so a public copy also has spending limits.
        site = self.server.site
        own_origin = site.origin if site else f"http://{self.headers.get('Host')}"
        if self.headers.get("Origin") != own_origin:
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

    @contextlib.contextmanager
    def _metered(self, kind: str, cost: int):
        """On a public copy, hold the call to its limits before it is made."""
        site = self.server.site
        if site is None:
            yield
            return
        header = self.headers.get("CF-Connecting-IP", "")
        visitor = guard.visitor_address(header, self.client_address[0])
        # "connection" on a hosted copy means everyone behind the proxy shares a limit.
        source = "connection" if guard.proxy_address(header) is None else "header"
        self._note = f" visitor={site.guard.tag(visitor)} from={source}"
        with site.guard.spend(kind, visitor, cost):
            self._note += f" reserved={cost}"
            yield

    def _recording_type(self, body: bytes) -> str:
        """The kind of audio that was uploaded, or a refusal."""
        kind = media_type(self.headers.get("Content-Type", ""))
        if kind not in config.AUDIO_TYPES:
            raise Refused(415, "That is not a recording this app can read.")
        if not body:
            raise Refused(400, "The recording was empty. Try again.")
        return kind

    def _lines(self, body: bytes, query: dict):
        kind = self._recording_type(body)
        language = query.get("language", [config.AUTO_LANGUAGE])[0]
        if language != config.AUTO_LANGUAGE and language not in config.LANGUAGES:
            raise Refused(400, "That language is not supported.")
        tone = query.get("tone", [""])[0]
        if tone and tone not in lines.TONES:
            raise Refused(400, "That tone is not available.")
        site = self.server.site
        with self._metered("lines", guard.RECORDING_COST):
            written = write_lines(
                self.server.client,
                body,
                kind,
                language,
                show_detail=site is None,
                tone=tone,
            )
        self._send_json(200, self._signed(written))

    def _line_sent(self, body: bytes):
        """(the request, its line, the line's language) from JSON, or a refusal."""
        if media_type(self.headers.get("Content-Type", "")) != "application/json":
            raise Refused(415, "Send JSON.")
        try:
            data = json.loads(body)
            text, language = data["text"], data["language"]
        except (ValueError, KeyError, TypeError) as error:
            raise Refused(400, "Send a text and a language.") from error
        if not _is_a_line(text, config.MAX_SPEAK_CHARS):
            raise Refused(400, "The line is empty or too long.")
        if not isinstance(language, str) or language not in config.LANGUAGES:
            raise Refused(400, "That language is not supported.")
        return data, text, language

    def _check_signed(self, token, line: str, language: str):
        # A public copy works only on the lines it wrote itself.
        site = self.server.site
        if site and not site.guard.signed(token, line, language):
            raise Refused(403, "Those lines have expired. Talk again to make new ones.")

    def _speak(self, body: bytes, query: dict):
        data, text, language = self._line_sent(body)
        self._check_signed(data.get("token"), text, language)
        audio = self._bought_once_for_examples(
            ("voice", language, text),
            "speak",
            len(text) * guard.SPEECH_COST_PER_CHAR,
            functools.partial(self.server.client.speak, text, language),
        )
        self._send(200, "audio/mpeg", audio)

    def _bought_once_for_examples(self, key: tuple, kind: str, cost: int, ask):
        """ask(), metered. Anyone can have the example, so what is bought for its lines
        is kept. `key` ends with the language and the line."""
        found = self.server.example_answers.get(key)
        if found is None:
            with self._metered(kind, cost):
                found = ask()
            language, line = key[-2:]
            if line in EXAMPLES.get(language, ()):
                self.server.example_answers = {**self.server.example_answers, key: found}
        return found

    def _example(self, body: bytes, query: dict):
        """Four ready-made lines. Nothing is sent to Sarvam, so nothing is metered."""
        if media_type(self.headers.get("Content-Type", "")) != "application/json":
            raise Refused(415, "Send JSON.")
        try:
            language = json.loads(body)["language"]
        except (ValueError, KeyError, TypeError) as error:
            raise Refused(400, "Send a language.") from error
        if not isinstance(language, str) or language not in EXAMPLES:
            raise Refused(400, "There is no example in that language.")
        written = {
            "example": True,
            "transcript": "",
            "spoken_language": MEANINGS_IN[language],
            "language": language,
            "lines": list(EXAMPLES[language]),
        }
        self._send_json(200, self._signed(written))

    def _signed(self, written: dict) -> dict:
        """On a public copy, each line goes out with the token that lets it come back."""
        site = self.server.site
        if site is None:
            return written
        language = written["language"]
        tokens = [site.guard.sign(line, language) for line in written["lines"]]
        return {**written, "tokens": tokens}

    def _line_said_back(self) -> str:
        """The line being practised. It travels in a header so no log picks it up."""
        header = self.headers.get("X-Line", "")
        try:
            line = unquote(header, errors="strict") if header.isascii() else ""
        except UnicodeDecodeError:
            line = ""
        if not line.strip() or len(line) > config.MAX_LINE_CHARS:
            raise Refused(400, "The line is empty or too long.")
        return line

    def _heard(self, body: bytes, query: dict):
        kind = self._recording_type(body)
        language = query.get("language", [""])[0]
        if language not in config.LANGUAGES:
            raise Refused(400, "That language is not supported.")
        line = self._line_said_back()
        self._check_signed(self.headers.get("X-Token"), line, language)
        with self._metered("heard", guard.HEARD_COST):
            reply = self.server.client.transcribe(
                body, kind, language, heard.transcribe_mode(line)
            )
        transcript, _ = reply
        result = heard.compare(line, transcript)
        # Only for the line actually said, and only where the reply has word times.
        spoke = result["caught"] and heard.delivery(line, getattr(reply, "words", ()))
        if spoke:
            result = {**result, "delivery": spoke}
        self._send_json(200, {"transcript": transcript, **result})

    def _rewrite(self, body: bytes, query: dict):
        """The same line, punchier, shorter or easier to say."""
        data, text, language = self._line_sent(body)
        style = data.get("style")
        if not isinstance(style, str) or style not in rewrite.STYLES:
            raise Refused(400, "That change is not available.")
        self._check_signed(data.get("token"), text, language)
        site = self.server.site
        # It asks the chat model, as a reading aid does, so it shares that limit and price.
        cost = max(len(text) * guard.READING_COST_PER_CHAR, guard.REWRITE_MIN_COST)
        with self._metered("reading", cost):
            found = rewrite_line(
                self.server.client, text, language, style, show_detail=site is None
            )
        signed = {"token": site.guard.sign(found, language)} if site else {}
        self._send_json(200, {"text": found, **signed})

    def _lines_sent(self, body: bytes):
        """([(line, its token), ...], their language) from JSON, or a refusal."""
        if media_type(self.headers.get("Content-Type", "")) != "application/json":
            raise Refused(415, "Send JSON.")
        try:
            data = json.loads(body)
            language = data["language"]
            sent = [(entry["text"], entry.get("token")) for entry in data["lines"]]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise Refused(400, "Send your lines and a language.") from error
        if len(sent) != lines.LINE_COUNT or not all(_is_a_line(t) for t, _ in sent):
            raise Refused(400, "Send four lines, none of them empty or too long.")
        if not isinstance(language, str) or language not in config.LANGUAGES:
            raise Refused(400, "That language is not supported.")
        return sent, language

    def _postkit(self, body: bytes, query: dict):
        """A caption and hashtags for the four lines."""
        sent, language = self._lines_sent(body)
        for text, token in sent:
            self._check_signed(token, text, language)
        said = [text for text, _ in sent]
        site = self.server.site
        # It shares the reading aids' limit and price, with a floor for its longer reply.
        by_length = sum(map(len, said)) * guard.READING_COST_PER_CHAR
        with self._metered("reading", max(by_length, guard.POSTKIT_MIN_COST)):
            kit = write_post_kit(
                self.server.client, said, language, show_detail=site is None
            )
        self._send_json(200, kit)

    def _reading(self, body: bytes, query: dict):
        """A line in English letters, or what it means in another language."""
        data, text, language = self._line_sent(body)
        aid, target = data.get("aid"), data.get("target")
        client = self.server.client
        if aid == "roman" and language != "en-IN":
            ask = functools.partial(client.transliterate, text, language)
        elif (
            aid == "meaning"
            and isinstance(target, str)
            and target in config.LANGUAGES
            and target != language
        ):
            ask = functools.partial(client.translate, text, language, target)
        else:
            raise Refused(400, "That reading aid is not available for this line.")
        self._check_signed(data.get("token"), text, language)
        wanted = target if aid == "meaning" else ""
        found = self._bought_once_for_examples(
            (aid, wanted, language, text),
            "reading",
            len(text) * guard.READING_COST_PER_CHAR,
            ask,
        )
        self._send_json(200, {"text": found})

    def _send_json(self, status: int, data: dict):
        body = json.dumps(data, ensure_ascii=False).encode()
        self._send(status, "application/json; charset=utf-8", body)

    def _send(self, status: int, kind: str, body: bytes, cache: str = None):
        # Cloudflare, in front of a public copy, can swap its own page in for a 502
        # and the person would never see our sentence.
        if status == 502 and self.server.site:
            status = 503
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        headers = SECURITY_HEADERS
        if cache:
            headers = {**headers, "Cache-Control": cache}
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def create_server(
    client, port: int = config.PORT, quiet: bool = False, site=None
) -> ThreadingHTTPServer:
    """A server bound to this computer only, or, given `site`, the public copy."""
    bind = config.PUBLIC_BIND if site else HOST
    server = ThreadingHTTPServer((bind, port), Handler)
    bound = server.server_address[1]
    server.client = client
    server.example_answers = {}
    server.quiet = quiet
    server.site = site
    # Not "localhost": another program could answer to that name on the IPv6 side.
    server.allowed_hosts = {site.host} if site else {f"127.0.0.1:{bound}"}
    return server
